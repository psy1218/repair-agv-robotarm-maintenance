import json
import unittest
from datetime import datetime, timezone

from agv.mqtt_client import status_frame
from agv.task_executor import TaskExecutor
from common.mqtt import PREFIX, TOPICS, decode
from simulator.agv_simulator import Arm, Clock, Navigation
from simulator.equipment import Equipment
from simulator.scenario_runner import config, command

STAMP = "2026-12-20T07:00:00Z"
NOW = datetime(2026, 12, 20, 7, 0, 1, tzinfo=timezone.utc)
MODE = "SIMULATION"


class Wire(unittest.TestCase):
    def setUp(self):
        self.eq = Equipment("EQ-02", "boot1")
        self.base = dict(timestamp=STAMP, execution_mode=MODE, agv_id="AGV-01")
        self.cmd = dict(time=STAMP, agv_id="AGV-01", task_id="t", is_finish=False,
                        execution_mode=MODE, expires_at="2026-12-20T07:00:03Z")

    def check(self, topic, frame, retained=False):
        data = decode(topic, json.dumps(frame).encode(), MODE, retained, NOW)
        self.assertEqual(data, frame)
        return data

    def test_equipment(self):
        self.assertEqual(self.eq.sample("NORMAL", False, STAMP, {}), (None, None))
        for observed, valid, expected, raised in [
                ("NORMAL", True, "NORMAL", False), ("FAULT", True, "FAULT", True),
                ("FAULT", True, "FAULT", False), ("NORMAL", False, "FAULT", False),
                ("NORMAL", True, "NORMAL", False)]:
            frame, fault = self.eq.sample(observed, valid, STAMP, {})
            self.check("repair/equipment/EQ-02/status", frame)
            self.assertEqual(frame["status"], expected)
            self.assertEqual(bool(fault), raised)
            if fault:
                self.check("repair/equipment/fault", fault)
                with self.assertRaises(ValueError):
                    self.check("repair/equipment/fault", fault, True)
        with self.assertRaises(ValueError):
            self.check("repair/equipment/EQ-01/status", frame)

    def test_command(self):
        topic = PREFIX + "command"
        auto = dict(self.cmd, **command(), event_id="e", arg_string="EQ-02")
        self.check(topic, auto)
        self.check(topic, dict(auto, cmd_string="VERIFY", recovered=True))
        for action in ("FORWARD", "ARM_LEFT", "ARM_BACKWARD", "GRIP_OPEN", "ARM_HOME"):
            self.check(topic, dict(self.cmd, cmd_string=action))
            with self.assertRaises(ValueError):
                self.check(topic, dict(self.cmd, cmd_string=action, expires_at=STAMP))
        with self.assertRaises(ValueError):
            self.check(topic, dict(self.cmd, cmd_string="ARM_SPIN"))
        for action in ("STOP", "ABORT"):
            self.check(topic, dict(self.cmd, cmd_string=action, expires_at=STAMP))
        for data in [dict(auto, error_code="E201"), dict(auto, execution_mode="REAL"),
                     dict(auto, expires_at=STAMP), dict(auto, is_finish=0),
                     dict(auto, cmd_string="RESET"), dict(auto, arg_string="EQ-01")]:
            with self.assertRaises(ValueError):
                self.check(topic, data)
        with self.assertRaises(ValueError):
            self.check(topic, auto, True)

    def test_agv(self):
        clock, cfg = Clock(), config()
        ex = TaskExecutor(cfg, Navigation(cfg, clock), Arm(clock), clock)
        ex.set_connected(True)
        task = command()
        self.assertTrue(ex.dispatch(task))
        ack = dict(task_id=task["task_id"], accepted=True, reason=None)
        self.check(PREFIX + "status", status_frame(ex, "b", 1, STAMP, ack))
        self.check(PREFIX + "result", dict(self.base, task_id=task["task_id"],
                   equipment_id="EQ-02", error_code="E202", result="SUCCESS", message="ok"))
        self.check(PREFIX + "telemetry", dict(self.base, boot_id="b", sequence=1,
                                             sensor_valid=True, sensor_data={}))
        self.check(PREFIX + "availability", dict(self.base, boot_id="b", status="offline"))
        self.assertEqual(len(TOPICS), 8)

    def test_invalid_json(self):
        for wire in (b"{", b"[]", b'{"x":1,"x":2}', b'{"x":NaN}'):
            with self.assertRaises(ValueError):
                decode(PREFIX + "command", wire, MODE)
