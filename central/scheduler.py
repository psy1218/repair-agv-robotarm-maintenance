"""Single-threaded controller. All inputs, including timer ticks, run on the UI thread."""
import json
import sqlite3
import time
from collections import deque
from datetime import datetime, timezone
from uuid import uuid4

from common.constants import TASKS
from common.mqtt import PREFIX, TOPICS, decode


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Central:
    def __init__(self, config, publish, database, utc=time.time, clock=time.monotonic):
        self.cfg, self.publish = config, publish
        self.mode = config["execution_mode"]
        if self.mode != "SIMULATION":
            raise ValueError("P0 supports SIMULATION only")
        self.utc, self.clock = utc, clock
        self.db = sqlite3.connect(database)
        self.db.execute("CREATE TABLE IF NOT EXISTS events "
                        "(event TEXT PRIMARY KEY, task TEXT, target TEXT, detected TEXT, state TEXT)")
        with self.db:
            self.db.execute("UPDATE events SET state='ABORTED' WHERE state IN ('QUEUED','DISPATCHED')")
        self.log = deque(maxlen=80)
        self.queue = []
        self.equipment, self.received, self.retained = {}, {}, {}
        self.retired = set()
        self.active = self.agv = self.boot = None
        self.connected = self.idle = False
        self.control = "AUTO"

    def record(self, message):
        self.log.append(stamp(self.utc())[11:19] + " " + message)

    def link(self, connected):
        if not connected and self.connected:
            self.control = "HOLD"
            for task in self.queue:
                self.save(task, "ABORTED")
            self.queue.clear()
        self.connected = connected
        self.record("MQTT connected" if connected else "MQTT disconnected")
        self.reset_agv("connection changed")

    def reset_agv(self, reason):
        self.boot = self.agv = None
        self.idle = False
        if self.control == "MANUAL" or self.active:
            self.control = "HOLD"
        if self.active:
            self.finish("ABORTED", reason)

    def fresh(self, frame):
        return stamp(self.utc() - self.cfg["fresh_sec"]) <= frame["timestamp"] <= stamp(self.utc())

    def receive(self, topic, payload, retained=False):
        try:
            frame = decode(topic, payload, self.mode, retained)
        except (ValueError, RecursionError) as exc:
            self.record("Rejected " + str(exc))
            return
        kind = TOPICS[topic][0]
        if retained:
            self.retained[topic] = frame
            return
        if not self.connected:
            return
        self.check_timeout()
        if kind == "availability":
            # LWT timestamps can predate the entire session.
            boot = frame["boot_id"]
            if frame["status"] == "offline":
                if boot == self.boot:
                    self.reset_agv("LWT")
                    self.record("AGV offline")
            elif self.fresh(frame) and self.boot != boot:
                if self.boot:
                    self.reset_agv("AGV reboot")
                self.boot = boot
            return
        if not self.fresh(frame):
            self.record("Stale/future " + topic)
            return
        if kind in ("equipment_status", "fault"):
            self.sensor(frame, kind == "fault")
        elif kind == "agv_status" and frame["boot_id"] == self.boot:
            self.status(frame)
        elif kind == "result" and self.active:
            self.result(frame)

    def sensor(self, frame, fault):
        target, boot = frame["equipment_id"], frame["boot_id"]
        old = self.equipment.get(target)
        if (target, boot) in self.retired:
            return
        if old:
            if frame["timestamp"] < old["timestamp"]:
                return
            if boot != old["boot_id"]:
                self.retired.add((target, old["boot_id"]))
                if self.active and target == self.active["equipment_id"]:
                    self.stop("equipment reboot")
            elif frame["sequence"] <= old["sequence"]:
                # Mock ESP32 publishes status and fault with the same sequence.
                if not fault or any(frame.get(k) != v for k, v in old.items() if k != "priority"):
                    return
        self.equipment[target] = frame
        self.received[target] = stamp(self.utc())
        if fault and frame["sensor_valid"]:
            self.enqueue(frame)
        task = self.active
        if not task or target != task["equipment_id"]:
            return
        if frame.get("event_id", task["event_id"]) != task["event_id"]:
            self.stop("fault changed")
        elif (self.success and frame["sensor_valid"] and frame["status"] == "NORMAL"
              and frame["timestamp"] > self.success and boot == task["boot_id"]
              and frame["sequence"] > task["sequence"]):
            self.verify(True)

    def enqueue(self, frame):
        target = frame["equipment_id"]
        task = dict(frame, task_id=uuid4().hex)
        busy = any(t and t["equipment_id"] == target for t in self.queue + [self.active])
        state = "SUPPRESSED" if busy else "QUEUED"
        with self.db:
            inserted = self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?)",
                                       (task["event_id"], task["task_id"], target,
                                        task["timestamp"], state)).rowcount
        if inserted and not busy:
            self.queue.append(task)
            self.queue.sort(key=lambda t: self.cfg["priority"].get(t["error_code"], t["priority"]))
            self.record(target + " QUEUED")

    def save(self, task, state):
        with self.db:
            self.db.execute("UPDATE events SET state=? WHERE event=?", (state, task["event_id"]))
        self.record(task["equipment_id"] + " " + state + " " + task["task_id"][:8])

    def ready(self):
        return bool(self.connected and self.boot and self.idle and self.agv and self.fresh(self.agv))

    def tick(self):
        self.check_timeout()
        if self.active or self.control != "AUTO" or not self.ready() or self.agv["mode"] != "AUTO":
            return
        while self.queue:
            task = self.queue.pop(0)
            latest = self.equipment[task["equipment_id"]]
            if (not latest["sensor_valid"] or not self.fresh(latest) or latest["status"] != "FAULT"
                    or latest.get("event_id") != task["event_id"] or latest["boot_id"] != task["boot_id"]):
                self.save(task, "ABORTED")
                continue
            self.active, self.idle = task, False
            self.acked, self.success = False, None
            self.stage = "DISPATCHED"
            self.started = stamp(self.utc())
            self.deadline = self.clock() + self.cfg["ack_sec"]
            self.save(task, self.stage)
            if not self.send(TASKS[task["equipment_id"]][1], task):
                self.finish("FAILED", "publish")
            break

    def status(self, frame):
        if self.agv and (frame["sequence"] <= self.agv["sequence"]
                         or frame["timestamp"] < self.agv["timestamp"]):
            return
        self.agv = frame
        task = self.active
        if not task:
            self.idle = frame["state"] == "IDLE" and frame["task_id"] is None
            return
        if frame["timestamp"] < self.started:
            return
        ack = frame.get("ack", {})
        if not self.acked and ack.get("task_id") == task["task_id"]:
            if not ack["accepted"]:
                self.finish("FAILED", ack["reason"] or "rejected")
                return
            if frame["task_id"] == task["task_id"]:
                self.acked = True
                self.deadline = self.clock() + self.cfg["task_sec"]
                self.record("ACK")
        if self.acked and frame["task_id"] != task["task_id"]:
            self.stop("AGV task mismatch")
        elif frame["mode"] != "AUTO":
            self.stop("manual conflict")
        elif frame["task_id"] == task["task_id"]:
            state = frame["state"]
            if state in ("FAILED", "ABORTED"):
                self.finish(state, "AGV")
            elif self.acked and not self.success and state not in ("IDLE", "COMPLETED", "VERIFYING"):
                self.stage = state

    def result(self, frame):
        if (not self.acked or frame["timestamp"] < self.started
                or any(frame[k] != self.active[k] for k in ("task_id", "equipment_id", "error_code"))):
            return
        if frame["result"] != "SUCCESS":
            self.finish(frame["result"], frame["message"])
        elif not self.success:
            self.success = frame["timestamp"]
            self.stage = "VERIFYING"
            self.deadline = self.clock() + self.cfg["verify_sec"]
            self.record("VERIFYING")

    def check_timeout(self):
        if self.active and self.clock() >= self.deadline:
            if self.success:
                self.verify(False)
            else:
                self.send("STOP")
                self.control = "HOLD"
                self.finish("FAILED", "task timeout" if self.acked else "ACK timeout")
        elif self.active and not self.fresh(self.agv):
            self.stop("AGV status timeout")

    def verify(self, recovered):
        sent = self.send("VERIFY", self.active, recovered=recovered)
        self.finish("COMPLETED" if sent and recovered else "FAILED",
                    "sensor verification" if sent else "VERIFY publish failed")

    def finish(self, state, reason):
        self.save(self.active, state)
        self.record(reason)
        self.active = None
        self.idle = False

    def stop(self, reason="operator"):
        self.send("STOP")
        if self.control != "MANUAL":
            self.control = "HOLD"
        self.idle = False
        if self.active:
            self.finish("ABORTED", reason)

    def select(self, mode):
        if self.active or not self.ready() or mode not in ("AUTO", "MANUAL"):
            self.record("Wait for live IDLE")
            return False
        self.control = mode
        return True

    def move(self, direction):
        if (self.control != "MANUAL" or not self.ready() or self.active
                or direction not in ("FORWARD", "BACKWARD", "LEFT", "RIGHT")):
            self.record("Manual move blocked")
            return False
        self.idle = False
        return self.send(direction)

    def send(self, action, task=None, **fields):
        now = self.utc()
        data = dict(agv_id="AGV-01", task_id=uuid4().hex, time=stamp(now),
                    execution_mode=self.mode, cmd_string=action, is_finish=False, **fields)
        if task:
            data.update({k: task[k] for k in ("task_id", "equipment_id", "event_id", "error_code")})
            data["arg_string"] = task["equipment_id"]
        if action != "STOP":
            data["expires_at"] = stamp(now + (5 if task else 2))
        topic = PREFIX + "command"
        payload = json.dumps(data)
        decode(topic, payload, self.mode, now=datetime.fromtimestamp(now, timezone.utc))
        _, qos, retain = TOPICS[topic]
        ok = self.connected and self.publish(topic, payload, qos, retain)
        self.record(action + (" submitted" if ok else " publish failed"))
        return ok
