import json
import tempfile
import unittest
from pathlib import Path

from agv.mqtt_client import status_frame
from agv.task_executor import TaskExecutor
from central.scheduler import Central, stamp
from common.mqtt import PREFIX, TOPICS
from simulator.agv_simulator import Arm, Clock, Navigation
from simulator.equipment import Equipment
from simulator.scenario_runner import config


class TestCentral(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.utc = lambda: 1797750000 + self.clock()
        self.sent = []
        self.cfg = json.loads(Path("central/config.example.json").read_text())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = str(Path(tmp.name) / "test.db")
        self.eq = Equipment("EQ-02", "esp")
        self.start()

    def publish(self, topic, payload, qos, retain):
        self.assertEqual((topic, qos, retain), (PREFIX + "command", 1, False))
        self.sent.append(json.loads(payload))
        return True

    def start(self):
        self.c = Central(self.cfg, self.publish, self.db, self.utc, self.clock)
        self.addCleanup(self.c.db.close)
        self.c.link(True)
        self.base = dict(agv_id="AGV-01", execution_mode="SIMULATION", timestamp=stamp(self.utc()))
        self.online = dict(self.base, boot_id="agv", status="online")
        self.feed("availability", self.online)
        self.idle = dict(self.base, boot_id="agv", sequence=1, mode="AUTO", state="IDLE",
                         current_area=None, task_id=None)
        self.feed("agv_status", self.idle)

    def feed(self, kind, data, retained=False):
        topic = next(t for t, (k, _, _) in TOPICS.items() if k == kind and
                     (k != "equipment_status" or data["equipment_id"] in t))
        self.c.receive(topic, json.dumps(data).encode(), retained)

    def fault(self, eq=None):
        status, fault = (eq or self.eq).sample("FAULT", True, stamp(self.utc()), {})
        self.feed("equipment_status", status)
        self.feed("fault", fault)
        return fault

    def dispatch(self):
        self.event = self.fault()
        self.c.tick()
        self.task = self.sent[-1]
        self.ack = dict(task_id=self.task["task_id"], accepted=True, reason=None)
        self.status = dict(self.idle, task_id=self.task["task_id"], ack=self.ack,
                           sequence=2, state="NAVIGATING")
        self.result = dict(self.base, task_id=self.task["task_id"], result="SUCCESS",
                           equipment_id="EQ-02", error_code="E202", message="done")

    def success(self):
        self.dispatch()
        self.feed("agv_status", self.status)
        self.feed("result", self.result)
        self.assertEqual(self.c.stage, "VERIFYING")

    def test_executor_roundtrip(self):
        self.dispatch()
        cfg = config()
        nav, arm = Navigation(cfg, self.clock), Arm(self.clock)
        ex = TaskExecutor(cfg, nav, arm, self.clock)
        ex.set_connected(True)
        self.assertTrue(ex.dispatch(self.task))
        self.feed("agv_status", status_frame(ex, "agv", 2, stamp(self.utc()), self.ack))
        nav.dock()
        ex.tick()
        for _ in range(4):
            self.clock.advance(.25)
            nav.frame()
            ex.tick()
        ex.tick()
        arm.s.update(busy=False, arm_safe=True, result="SUCCESS")
        self.assertEqual(ex.tick(), "VERIFYING")
        self.feed("result", dict(self.result, timestamp=stamp(self.utc())))
        for _ in range(4):
            self.clock.advance(.25)
            nav.frame()
            self.assertEqual(ex.tick(), "VERIFYING")
        frame, _ = self.eq.sample("NORMAL", True, stamp(self.utc()), {"contamination": 0})
        self.feed("equipment_status", frame)
        verify = self.sent[-1]
        self.assertEqual(verify["cmd_string"], "VERIFY")
        self.assertTrue(verify["recovered"])
        self.assertTrue(ex.verified(verify["task_id"], verify["equipment_id"], verify["recovered"]))
        self.assertEqual(self.c.db.execute("SELECT state FROM events").fetchone(), ("COMPLETED",))

    def test_priority_duplicates(self):
        event = self.fault()
        self.feed("fault", event)
        self.fault(Equipment("EQ-01", "esp"))
        self.c.tick()
        self.assertEqual(self.sent[0]["cmd_string"], "RESET")
        self.assertEqual(len(self.c.queue), 1)

    def test_fifo(self):
        self.cfg["priority"].clear()
        self.fault()
        self.fault(Equipment("EQ-01", "esp"))
        self.c.tick()
        self.assertEqual(self.sent[0]["cmd_string"], "CLEAN")

    def test_no_preemption_or_manual(self):
        self.dispatch()
        self.fault(Equipment("EQ-01", "esp"))
        self.assertFalse(self.c.select("MANUAL"))
        self.assertFalse(self.c.move("LEFT"))
        self.c.stop()
        self.assertFalse(self.c.select("MANUAL"))
        self.feed("agv_status", dict(self.idle, sequence=3))
        self.assertTrue(self.c.select("MANUAL"))
        self.assertTrue(self.c.move("LEFT"))
        self.c.tick()
        self.assertEqual([x["cmd_string"] for x in self.sent], ["CLEAN", "STOP", "LEFT"])
        self.assertGreater(self.sent[-1]["expires_at"], self.sent[-1]["time"])

    def test_ack_timeout(self):
        self.dispatch()
        self.feed("agv_status", self.status, True)
        self.feed("agv_status", dict(self.status, ack=dict(self.ack, task_id="other")))
        self.feed("result", self.result)
        self.clock.advance(5)
        self.c.tick()
        self.assertEqual(self.sent[-1]["cmd_string"], "STOP")
        self.assertIsNone(self.c.active)

    def test_rejected(self):
        self.dispatch()
        self.feed("agv_status", dict(self.status, ack=dict(self.ack, accepted=False)))
        self.assertIsNone(self.c.active)

    def test_fault_persists(self):
        self.success()
        self.clock.advance(9)
        self.feed("result", self.result)
        self.feed("equipment_status", self.eq.sample("FAULT", True, stamp(self.utc()), {})[0])
        self.clock.advance(1)
        self.c.tick()
        self.assertFalse(self.sent[-1]["recovered"])

    def test_bad_evidence(self):
        self.success()
        self.clock.advance(2)
        frame, _ = self.eq.sample("NORMAL", True, stamp(self.utc()), {})
        self.feed("equipment_status", frame, True)
        self.feed("equipment_status", dict(frame, equipment_id="EQ-01"))
        self.feed("equipment_status", dict(frame, sequence=1))
        self.feed("equipment_status", dict(frame, timestamp=self.result["timestamp"]))
        self.feed("equipment_status", dict(frame, sequence=3, sensor_valid=False))
        self.assertEqual(len(self.sent), 1)
        self.feed("equipment_status", dict(frame, boot_id="new"))
        self.assertEqual(self.sent[-1]["cmd_string"], "STOP")

    def test_bad_json_and_mode(self):
        self.c.receive("repair/equipment/fault", b"{")
        event = self.eq.sample("FAULT", True, stamp(self.utc()), {})[1]
        self.feed("fault", dict(event, execution_mode="REAL"))
        self.feed("fault", event, True)
        self.c.tick()
        self.assertFalse(self.sent)

    def test_disconnect(self):
        self.dispatch()
        self.c.link(False)
        self.c.link(True)
        self.feed("availability", self.online, True)
        self.feed("agv_status", self.idle, True)
        self.assertFalse(self.c.ready())
        self.assertIsNone(self.c.active)

    def test_disconnect_cancels_pending_dispatch(self):
        self.fault()
        self.c.link(False)
        self.c.link(True)
        self.feed("availability", self.online)
        self.feed("agv_status", self.idle)
        self.c.tick()
        self.assertEqual(self.c.control, "HOLD")
        self.assertFalse(self.c.queue)
        self.assertFalse(self.sent)

    def test_lost_task_during_verification(self):
        self.success()
        self.feed("agv_status", dict(self.idle, sequence=3))
        self.assertIsNone(self.c.active)
        self.assertEqual(self.sent[-1]["cmd_string"], "STOP")

    def test_lwt(self):
        self.dispatch()
        self.feed("availability", dict(self.online, status="offline", timestamp=stamp(0)))
        self.assertIsNone(self.c.active)
        self.assertIsNone(self.c.boot)

    def test_restart(self):
        self.dispatch()
        self.c.db.close()
        self.start()
        self.feed("fault", self.event)
        self.c.tick()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.c.db.execute("SELECT state FROM events").fetchone(), ("ABORTED",))

    def test_fault_first_and_wrong_result(self):
        status, event = self.eq.sample("FAULT", True, stamp(self.utc()), {})
        self.feed("fault", event)
        self.feed("equipment_status", status)
        self.feed("fault", dict(event, event_id="different", sequence=2))
        self.c.tick()
        self.assertEqual(len(self.sent), 0)
        self.assertFalse(self.c.queue)

    def test_result_identity_and_status_timeout(self):
        self.dispatch()
        self.feed("agv_status", self.status)
        self.feed("result", dict(self.result, task_id="old"))
        self.feed("result", dict(self.result, equipment_id="EQ-01", error_code="E201"))
        self.assertIsNone(self.c.success)
        self.clock.advance(11)
        self.c.tick()
        self.assertEqual(self.sent[-1]["cmd_string"], "STOP")
        self.assertEqual(self.c.control, "HOLD")

    def test_publish_failed(self):
        self.c.publish = lambda *_: False
        self.fault()
        self.c.tick()
        self.assertIsNone(self.c.active)
        self.assertEqual(self.c.db.execute("SELECT state FROM events").fetchone(), ("FAILED",))
