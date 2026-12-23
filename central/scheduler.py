"""Single-threaded controller. All inputs, including timer ticks, run on the UI thread."""
import json
import sqlite3
import time
from collections import deque
from datetime import datetime, timezone
from uuid import uuid4

from central import floor
from common.constants import TASKS
from common.mqtt import PREFIX, TOPICS, decode


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


JOINTS = ("base", "shoulder", "elbow", "gripper")
MOVES = ("FORWARD", "BACKWARD", "LEFT", "RIGHT")
# command: (joint, sign). ARM_HOME moves every joint to 0.
JOG = dict(ARM_LEFT=("base", 1), ARM_RIGHT=("base", -1), ARM_UP=("shoulder", 1), ARM_DOWN=("shoulder", -1),
           ARM_FORWARD=("elbow", 1), ARM_BACKWARD=("elbow", -1), GRIP_OPEN=("gripper", 1), GRIP_CLOSE=("gripper", -1))


AHEAD = 2  # Seconds.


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
            for column in ("started", "ended", "reason", "mode", "proof", "skip"):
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
        self.parked = None  # Real AGV that the mock one replaced. It may come back with the same boot_id.
        self.drops = 0  # Lost broker connections since the start. Display only.
        self.control = "AUTO"
        self.hold_reason = None
        self.place, self.trail, self.told = None, deque(maxlen=400), set()
        self.arm = None  # Last reported joint angles. Display only.
        self.scene = 0  # Layout shown on the map. Display only.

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
                "SELECT task,target,detected,started,ended,state,reason,mode,proof,"
                "CAST(strftime('%s',ended)-strftime('%s',started) AS INTEGER) "
                "FROM events ORDER BY rowid DESC LIMIT 50")
            self.recent = []
            for task, target, detected, start, end, state, reason, mode, proof, duration in rows:
                code, action = TASKS[target]
                self.recent.append(dict(task=task, target=target, code=code, action=action,
                                        detected=detected, started=start, ended=end, state=state,
                                        reason=reason, mode=mode, seconds=duration,
                                        proof=json.loads(proof or "{}")))
            self.history_version = self.db.total_changes
        return self.recent

    def stats(self, target=None):
        """Finished tasks of the local day. Recovery runs from detection to the confirmed end."""
        today = datetime.fromtimestamp(self.utc()).strftime("%Y-%m-%d")
        faults = self.db.execute("SELECT COUNT(*) FROM events WHERE state!='SUPPRESSED' AND "
                                 "date(detected,'localtime')=? AND target=COALESCE(?,target)",
                                 (today, target)).fetchone()[0]
        done, closed, seconds = self.db.execute(
            "SELECT SUM(state='COMPLETED'), COUNT(*), AVG(CASE WHEN state='COMPLETED' AND skip IS NULL THEN "
            "strftime('%s',ended)-strftime('%s',detected) END) FROM events "
            "WHERE state IN ('COMPLETED','FAILED','ABORTED') AND date(ended,'localtime')=? "
            "AND target=COALESCE(?,target)", (today, target)).fetchone()
        return dict(faults=faults, done=done or 0, rate=round(100*done/closed) if closed else None,
                    seconds=None if seconds is None else round(seconds))

    def restart_average(self):
        """Average recovery starts again. Every task stays in the history, and a running one still counts."""
        with self.db:
            self.db.execute("UPDATE events SET skip='1' WHERE state IN ('COMPLETED','FAILED','ABORTED')")

    def link(self, connected):
        if not connected and self.connected:
            self.drops += 1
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

    def position(self):
        """Newest reported position, or None. Display only: no decision uses it."""
        p = self.place
        return p if p and self.connected and self.clock()-p["at"] <= 3 else None

    def angles(self):
        """Newest reported joint angles in degrees, or None."""
        a = self.arm
        return a["deg"] if a and self.connected and self.clock()-a["at"] <= 3 else None

    def arm_reading(self, data):
        values = data["arm_deg"]
        if not isinstance(values, dict) or set(values) != set(JOINTS) or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) <= 360 for v in values.values()):
            raise ValueError("arm_deg needs base, shoulder, elbow and gripper")
        self.arm = dict(deg=values, at=self.clock())

    def moving(self):
        """The layout may only change while nothing drives."""
        a = self.agv
        return bool(self.active or self.queue or a and self.connected and self.fresh(a) and a["state"] != "IDLE")

    def choose_scene(self, number):
        if number not in range(len(floor.SCENES)) or self.moving():
            return False
        self.scene = number
        self.trail.clear()
        self.record(f"구역 맵 · 시나리오 {floor.SCENES[number]["number"]}")
        return True

    def telemetry(self, frame):
        mock, now, old = frame["boot_id"].startswith("mock-"), self.clock(), self.place
        if old and now-old["at"] <= 3 and mock and not old["mock"]:
            return  # The real vehicle is reporting, so the mock one is not drawn.
        if old and old["boot"] == frame["boot_id"] and frame["sequence"] <= old["sequence"]:
            return
        if not frame["sensor_valid"]:
            if old and old["boot"] == frame["boot_id"]:
                self.place = None
            return
        data = frame["sensor_data"]
        if "arm_deg" in data:
            try:
                self.arm_reading(data)
            except ValueError as exc:
                self.tell_once("Rejected " + str(exc))  # The position in the same message is still good.
            if "x_cm" not in data and "y_cm" not in data:
                return
        x, y, heading = floor.reading(data)
        if old and old["mock"] != mock:
            self.trail.clear()
        elif self.trail and (not old or now-old["at"] > 3 or abs(x-old["x"])+abs(y-old["y"]) > 40):
            self.trail.append(None)  # A gap or a correction is not a driven line.
        self.trail.append((x, y))
        self.place = dict(x=x, y=y, heading=heading, boot=frame["boot_id"], sequence=frame["sequence"], mock=mock, at=now)

    def tell_once(self, text):
        """Twice a second would push everything else out of the log."""
        if text not in self.told and len(self.told) < 20:
            self.told.add(text)
            self.record(text)

    def fresh(self, frame):
        """The AGV clock may run a little ahead. A result is sent once, so it must not be lost for that."""
        ahead = AHEAD if "agv_id" in frame else 0
        return stamp(self.utc() - self.cfg["fresh_sec"]) <= frame["timestamp"] <= stamp(self.utc() + ahead)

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
            text = "Rejected " + str(exc)
            self.tell_once(text) if topic == PREFIX + "telemetry" else self.record(text)
            return
        kind = TOPICS[topic][0]
        if retained:
            self.retained[topic] = frame
            return
        if not self.connected:
            return
        self.check_timeout()
        if kind == "telemetry":
            try:
                if self.fresh(frame):
                    self.telemetry(frame)
                else:
                    self.tell_once("AGV position has a wrong clock")
            except ValueError as exc:
                self.tell_once("Rejected " + str(exc))
            return
        if kind == "availability":
            # LWT timestamps can predate the entire session.
            boot = frame["boot_id"]
            if frame["status"] == "offline":
                if boot == self.boot:
                    self.reset_agv("LWT")
                    self.record("AGV offline")
                    if boot.startswith("mock-"):
                        self.retired_agv.discard(self.parked)  # The real AGV kept running behind the mock one.
            elif self.fresh(frame) and self.boot != boot and boot not in self.retired_agv:
                if self.last_boot and self.last_boot != boot:
                    self.retired_agv.add(self.last_boot)
                    if boot.startswith("mock-") and not self.last_boot.startswith("mock-"):
                        self.parked = self.last_boot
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
        if target in self.cfg.get("external", ()) and boot.startswith("mock-"):
            return  # A request to the real board. Only the board reports this equipment.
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
        proof, data = task["proof"], frame["sensor_data"]
        if frame["sensor_valid"] and data.get("reset") == 1:
            proof.setdefault("reset", frame["timestamp"])
        if frame.get("event_id", task["event_id"]) != task["event_id"]:
            self.stop("fault changed")
        elif (self.success and frame["sensor_valid"] and frame["status"] == "NORMAL"
              and frame["timestamp"] > self.success and boot == task["boot_id"]
              and frame["sequence"] > task["sequence"]):
            proof["normal"] = frame["timestamp"]
            self.verify(True)

    def enqueue(self, frame):
        target = frame["equipment_id"]
        # Times the equipment and the AGV reported. The decision itself does not use them.
        task = dict(frame, task_id=uuid4().hex, proof=dict(fault=frame["timestamp"]))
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
            self.db.execute(f"UPDATE events SET state=?, {field}=?, reason=?, proof=? WHERE event=?",
                            (state, stamp(self.utc()), reason, json.dumps(task["proof"]), task["event_id"]))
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
                self.deadline = self.clock() + self.allowed("task_sec")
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
            self.success = self.active["proof"]["work"] = frame["timestamp"]
            self.active["proof"]["mock_agv"] = self.boot.startswith("mock-")
            self.stage = "VERIFYING"
            self.deadline = self.clock() + self.allowed("verify_sec")
            self.record("VERIFYING")

    def allowed(self, name):
        """The real AGV is slow, and it hides the EQ-02 window until it has moved away. The mock one waits by itself."""
        value = self.cfg[name] if self.boot.startswith("mock-") else self.cfg.get("real_" + name, self.cfg[name])
        return value[self.active["equipment_id"]] if isinstance(value, dict) else value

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
                or direction not in MOVES + tuple(JOG) + ("ARM_HOME",)):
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
