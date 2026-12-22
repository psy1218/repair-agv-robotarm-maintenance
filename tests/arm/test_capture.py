import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from agv.arm_controller import ArmController
from agv.drivers.arm.mock import MockDriver
from agv.pose_manager import PoseManager, validate_pose
from hardware.arm_capture import main
from simulator.scenario_runner import config


class Checks(unittest.TestCase):
    def test_strict_stop(self):
        driver = MockDriver()
        driver.sample = lambda: ("HOME", 1)
        arm = ArmController(config(), driver)
        self.addCleanup(arm.close)
        self.assertFalse(arm.initialize())
        self.assertFalse(arm.get_status()["arm_safe"])

    def test_timers(self):
        for key in ("status_ttl_sec", "work_timeout_sec"):
            for value in (False, 0, -1, float("nan"), float("inf")):
                with self.assertRaises(ValueError):
                    ArmController(dict(config(), **{key: value}))

    def test_primitives(self):
        driver = MockDriver()
        poses = PoseManager(driver)
        poses.open_gripper()
        poses.close_gripper()
        poses.home()
        self.assertEqual(driver.history, ["OPEN", "CLOSE", "HOME"])
        values = dict.fromkeys(("base", "shoulder", "elbow", "gripper"), 1)
        with self.assertRaises(ValueError):
            validate_pose(values, values, dict.fromkeys(values))


class Capture(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sample.json"
        self.args = ["--read-scs", "--port", "FAKE", "--label", "trial",
                     "--output", str(self.path), "--ids", "4", "2", "1", "3"]
        # Exercise the bundled packet encoder and decoder without a UART.
        serial = Mock()
        modules = patch.dict(sys.modules, serial=serial)
        modules.start()
        self.addCleanup(modules.stop)
        from agv.vendor.SCSCtrl.scservo_sdk import port_handler
        substitute = patch.object(port_handler, "serial", serial)
        substitute.start()
        self.addCleanup(substitute.stop)
        self.bus = serial.Serial.return_value
        self.bus.write.side_effect = self.respond
        self.bus.read.side_effect = self.read
        self.speed = self.drift = self.error = 0

    def respond(self, packet):
        self.assertEqual(packet[3:7], [4, 2, 56, 4])
        self.assertIn(packet[2], (1, 2, 3, 4))
        data = [packet[2], 6, self.error, 1,
                packet[2] + self.drift * self.bus.write.call_count, 0, self.speed]
        self.buffer = bytes([255, 255] + data + [~sum(data) & 255])
        return len(packet)

    def read(self, count):
        chunk, self.buffer = self.buffer[:count], self.buffer[count:]
        return chunk

    def reject(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            main(self.args)
        self.assertEqual(ctx.exception.code, 2)

    def test_capture(self):
        main(self.args)
        self.assertEqual(self.bus.write.call_count, 12)
        self.bus.close.assert_called_once()
        original = self.path.read_bytes()
        record = json.loads(original)
        self.assertIs(record["calibrated"], False)
        self.assertEqual(record["positions"]["base"], 260)
        self.assertEqual(record["positions"]["elbow"], 257)
        self.reject()
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual(self.bus.write.call_count, 12)

    def test_camera(self):
        self.args[-1] = "5"
        self.reject()
        self.bus.write.assert_not_called()

    def test_bad_frames(self):
        for field in ("speed", "drift", "error"):
            setattr(self, field, 1)
            self.reject()
            setattr(self, field, 0)
            self.assertFalse(self.path.exists())
        self.assertEqual(self.bus.close.call_count, 3)
