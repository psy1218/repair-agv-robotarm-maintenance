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
            columns = {row[1] for row in self.db.execute("PRAGMA table_info(events)")}
            for column in ("started", "ended", "reason", "mode"):
                if column not in columns:
                    self.db.execute("ALTER TABLE events ADD COLUMN " + column + " TEXT")
            self.db.execute("UPDATE events SET state='ABORTED', ended=?, reason='central restart' "
                            "WHERE state IN ('QUEUED','DISPATCHED')", (stamp(self.utc()),))
        self.history_version = -1
        self.log = deque(maxlen=80)
        self.queue = []
        self.equipment, self.received, self.retained = {}, {}, {}
        self.retired = set()
        self.active = self.agv = self.boot = None
        self.last_status = {}
        self.retired_agv = set()
        self.last_boot = None
        self.online_since = None
        self.wait_idle_until = None
        self.idle_after = None
        self.connected = self.idle = False
        self.control = "AUTO"
        self.hold_reason = None

    def hold(self, reason):
        """Keep the first cause: later events are usually its consequences."""
        if self.control != "HOLD":
            self.hold_reason = reason
        self.control = "HOLD"

    def record(self, message):
        # Display only. Wire messages and the database stay in UTC.
        self.log.append(datetime.fromtimestamp(self.utc()).strftime("%H:%M:%S ") + message)

    def history(self):
        if self.history_version != self.db.total_changes:
            rows = self.db.execute(
                "SELECT task,target,detected,started,ended,state,reason,mode,"
                "CAST(strftime('%s',ended)-strftime('%s',started) AS INTEGER) "
                "FROM events ORDER BY rowid DESC LIMIT 50")
            self.recent = []
            for task, target, detected, start, end, state, reason, mode, duration in rows:
                code, action = TASKS[target]
                self.recent.append(dict(task=task, target=target, code=code, action=action,
                                        detected=detected, started=start, ended=end, state=state,
                                        reason=reason, mode=mode, seconds=duration))
            self.history_version = self.db.total_changes
        return self.recent

    def stats(self, target=None):
        """Finished tasks of the local day. Recovery runs from detection to the confirmed end."""
        today = datetime.fromtimestamp(self.utc()).strftime("%Y-%m-%d")
        faults = self.db.execute("SELECT COUNT(*) FROM events WHERE state!='SUPPRESSED' AND "
                                 "date(detected,'localtime')=? AND target=COALESCE(?,target)",
                                 (today, target)).fetchone()[0]
        done, closed, seconds = self.db.execute(
            "SELECT SUM(state='COMPLETED'), COUNT(*), AVG(CASE WHEN state='COMPLETED' THEN "
            "strftime('%s',ended)-strftime('%s',detected) END) FROM events "
            "WHERE state IN ('COMPLETED','FAILED','ABORTED') AND date(ended,'localtime')=? "
            "AND target=COALESCE(?,target)", (today, target)).fetchone()
        return dict(faults=faults, done=done or 0, rate=round(100*done/closed) if closed else None,
                    seconds=None if seconds is None else round(seconds))

    def link(self, connected):
        if not connected and self.connected:
            self.hold("MQTT disconnected")
            for task in self.queue:
                self.save(task, "ABORTED", "MQTT disconnected")
            self.queue.clear()
        self.connected = connected
        self.record("MQTT connected" if connected else "MQTT disconnected")
        self.reset_agv("connection changed")

    def reset_agv(self, reason):
        self.boot = self.agv = None
        self.idle = False
        if self.control == "MANUAL" or self.active or self.wait_idle_until is not None:
            self.hold(reason)
        self.wait_idle_until = None
        if self.active:
            self.finish("ABORTED", reason)

    def fresh(self, frame):
        return stamp(self.utc() - self.cfg["fresh_sec"]) <= frame["timestamp"] <= stamp(self.utc())

    def sensor_source(self, target):
        if target in self.equipment:
            return "LIVE" if self.connected and self.fresh(self.equipment[target]) else "STALE"
        if "repair/equipment/" + target + "/status" in self.retained:
            return "RETAIN"
        return "UNKNOWN"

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
            elif self.fresh(frame) and self.boot != boot and boot not in self.retired_agv:
                if self.last_boot and self.last_boot != boot:
                    self.retired_agv.add(self.last_boot)
                if self.boot:
                    self.reset_agv("AGV reboot")
                self.boot = self.last_boot = boot
                self.online_since = frame["timestamp"]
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
            inserted = self.db.execute("INSERT OR IGNORE INTO events "
                                       "(event,task,target,detected,state,mode,reason) VALUES (?,?,?,?,?,?,?)",
                                       (task["event_id"], task["task_id"], target,
                                        task["timestamp"], state, self.mode, "busy" if busy else None)).rowcount
        if inserted and not busy:
            self.queue.append(task)
            self.queue.sort(key=lambda t: self.cfg["priority"].get(t["error_code"], t["priority"]))
            self.record(target + " QUEUED")

    def save(self, task, state, reason=None):
        field = "started" if state == "DISPATCHED" else "ended"
        with self.db:
            self.db.execute(f"UPDATE events SET state=?, {field}=?, reason=? WHERE event=?",
                            (state, stamp(self.utc()), reason, task["event_id"]))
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
                self.save(task, "ABORTED", "fault stale, changed or invalid")
                continue
            self.active, self.idle = task, False
            self.acked, self.success = False, None
            self.pending_result = None
            self.stage = "DISPATCHED"
            self.started = stamp(self.utc())
            self.deadline = self.clock() + self.cfg["ack_sec"]
            self.save(task, self.stage)
            if not self.send(TASKS[task["equipment_id"]][1], task):
                self.finish("FAILED", "publish")
            break

    def status(self, frame):
        # QoS 1 duplicates may survive reconnect within the same boot.
        previous = self.last_status.get(self.boot)
        if frame["timestamp"] < self.online_since or (previous and (
                frame["sequence"] <= previous["sequence"] or frame["timestamp"] < previous["timestamp"])):
            return
        self.last_status[self.boot] = frame
        self.agv = frame
        task = self.active
        if not task:
            self.idle = (frame["state"] == "IDLE" and frame["task_id"] is None
                         and (not self.idle_after or frame["timestamp"] >= self.idle_after))
            if self.idle and self.wait_idle_until is not None:
                self.wait_idle_until = None
                self.record("Live IDLE after VERIFY")
            elif frame["state"] in ("FAILED", "ABORTED"):
                self.wait_idle_until = None
                self.hold("AGV " + frame["state"])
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
                self.hold("AGV " + state)
                self.finish(state, "AGV")
            elif self.acked and self.pending_result:
                pending, self.pending_result = self.pending_result, None
                self.result(pending)
            elif self.acked and not self.success and state not in ("IDLE", "COMPLETED", "VERIFYING"):
                if self.stage != state:
                    self.record(task["equipment_id"] + " " + state)
                    self.stage = state

    def result(self, frame):
        if (frame["timestamp"] < self.started
                or any(frame[k] != self.active[k] for k in ("task_id", "equipment_id", "error_code"))):
            return
        if not self.acked:
            # A matching result never substitutes for acceptance or extends the ACK deadline.
            if not self.pending_result or frame["result"] != "SUCCESS":
                self.pending_result = frame
        elif frame["result"] != "SUCCESS":
            self.hold(frame["message"])
            self.finish(frame["result"], frame["message"])
        elif not self.success:
            self.success = frame["timestamp"]
            self.stage = "VERIFYING"
            self.deadline = self.clock() + self.cfg["verify_sec"]
            self.record("VERIFYING")

    def check_timeout(self):
        if self.wait_idle_until is not None and self.clock() >= self.wait_idle_until:
            self.wait_idle_until = None
            self.hold("no IDLE after VERIFY")
            self.record("VERIFY 이후 IDLE 미확인 · HOLD")
        if self.active and self.clock() >= self.deadline:
            if self.success:
                self.verify(False)
            else:
                self.send("STOP")
                reason = "task timeout" if self.acked else "ACK timeout"
                self.hold(reason)
                self.finish("FAILED", reason)
        elif self.active and not self.fresh(self.agv):
            self.stop("AGV status timeout")
        elif self.active and self.sensor_source(self.active["equipment_id"]) != "LIVE":
            self.stop("equipment heartbeat timeout")

    def verify(self, recovered):
        sent = self.send("VERIFY", self.active, recovered=recovered)
        if sent and recovered:
            self.wait_idle_until = self.clock() + self.cfg["ack_sec"]
        else:
            self.hold("sensor recovery timeout" if sent else "VERIFY publish failed")
        self.finish("COMPLETED" if sent and recovered else "FAILED",
                    ("sensor recovery confirmed" if recovered else "sensor recovery timeout")
                    if sent else "VERIFY publish failed")

    def finish(self, state, reason):
        self.save(self.active, state, None if state == "COMPLETED" else reason)
        self.record(reason)
        self.active = None
        self.idle = False
        self.idle_after = stamp(self.utc())

    def stop(self, reason="operator"):
        self.send("STOP")
        self.wait_idle_until = None
        self.idle_after = stamp(self.utc())
        if self.control != "MANUAL":
            self.hold(reason)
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
