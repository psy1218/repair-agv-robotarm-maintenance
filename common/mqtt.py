"""MQTT v1 wire validation. Supports only the keywords in messages.schema.json."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from common.constants import TASKS

SCHEMAS = json.loads(Path(__file__).with_name("messages.schema.json").read_text(
    encoding="utf8"))["$defs"]
PREFIX = "repair/agv/AGV-01/"
# topic -> (schema, QoS, retain)
TOPICS = {
    "repair/equipment/fault": ("fault", 1, False),
    PREFIX + "command": ("command", 1, False),
    PREFIX + "status": ("agv_status", 1, True),
    PREFIX + "result": ("result", 1, False),
    PREFIX + "availability": ("availability", 1, True),
    PREFIX + "telemetry": ("telemetry", 0, False),
}
for equipment in TASKS:
    TOPICS["repair/equipment/{}/status".format(equipment)] = ("equipment_status", 1, True)


def _matches(s, v):
    if "$ref" in s:
        return _matches(SCHEMAS[s["$ref"].split("/")[-1]], v)
    if "oneOf" in s:
        return sum(_matches(option, v) for option in s["oneOf"]) == 1
    if "enum" in s:
        return v in s["enum"]
    if "const" in s:
        return v is s["const"]
    t = s["type"]
    if isinstance(t, list):
        return any(_matches({"type": item}, v) for item in t)
    if t == "object":
        if not isinstance(v, dict) or not set(s.get("required", ())).issubset(v):
            return False
        if "properties" not in s:
            return True
        return all(k in s["properties"] and _matches(s["properties"][k], x)
                   for k, x in v.items())
    if t == "integer":
        return type(v) is int and v >= s["minimum"]
    if t == "string":
        return (isinstance(v, str) and bool(v.strip())
                and ("pattern" not in s or re.fullmatch(s["pattern"], v) is not None))
    return (t == "boolean" and type(v) is bool) or (t == "null" and v is None)


def _utc(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def decode(topic, payload, mode, retained=False, now=None):
    if topic not in TOPICS:
        raise ValueError("topic")
    kind, _, retain = TOPICS[topic]
    if retained and not retain:
        raise ValueError("retained event")
    if isinstance(payload, bytes):
        payload = payload.decode("utf8")
    data = json.loads(payload, object_pairs_hook=_unique)
    json.dumps(data, allow_nan=False)
    if not _matches(SCHEMAS[kind], data) or data["execution_mode"] != mode:
        raise ValueError("schema or mode")
    sent = _utc(data["time" if kind == "command" else "timestamp"])
    if kind == "equipment_status" and topic.split("/")[2] != data["equipment_id"]:
        raise ValueError("wrong device")
    if kind == "equipment_status" and data["status"] == "FAULT" and not (
            "event_id" in data and "error_code" in data):
        raise ValueError("fault identity")
    if "error_code" in data:
        target = data["equipment_id"]
        error, action = TASKS[target]
        if (data["error_code"] != error or data.get("arg_string", target) != target
                or data.get("cmd_string", action) not in (action, "VERIFY")):
            raise ValueError("target mismatch")
    if kind == "command" and data["cmd_string"] not in ("STOP", "ABORT"):
        if not sent <= (now or datetime.now(timezone.utc)) < _utc(data["expires_at"]):
            raise ValueError("expired or future command")
    return data
