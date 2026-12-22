import sys
import time
import unittest
from unittest.mock import Mock

from agv.arm_controller import ArmController
from agv.drivers.arm.hardware import HardwareDriver, JOINTS
from agv.drivers.arm.mock import MockDriver
from agv.pose_manager import PoseManager, validate_pose
from agv.task_executor import TaskExecutor
from simulator.agv_simulator import Clock, Navigation
from simulator.scenario_runner import command, config


class ArmTests(unittest.TestCase):
    def build(self, **options):
        self.cfg = dict(config(), **options)
        self.clock = Clock()
        self.driver = MockDriver()
        self.arm = ArmController(self.cfg, self.driver, self.clock)
        self.addCleanup(self.arm.close)
        return self.arm.initialize()

    def wait_for(self, predicate):
        end = time.monotonic() + 2
        while not predicate():
            if time.monotonic() >= end:
                self.fail(str(self.arm.get_status()))
            time.sleep(.005)

    def dock(self):
        self.assertTrue(self.build())
        self.nav = Navigation(self.cfg, self.clock)
        self.ex = TaskExecutor(self.cfg, self.nav, self.arm, self.clock)
        self.ex.set_connected(True)
        self.assertTrue(self.ex.dispatch(command()))
        self.nav.dock()
        self.assertEqual(self.ex.tick(), "SETTLING")
        for _ in range(4):
            self.clock.advance(.25)
            self.nav.frame()
            self.wait_for(lambda: self.arm.get_status()["updated_at"] == self.clock())
            self.ex.tick()
        self.assertEqual(self.ex.state, "WORK_READY")
        self.assertEqual(self.driver.history, [])

    def test_recheck(self):
        self.dock()
        self.nav.frame(docking_confirmed=False)
        self.assertEqual(self.ex.tick(), "FAILED")
        self.assertEqual(self.driver.history, [])

    def test_clean(self):
        self.dock()
        self.assertEqual(self.ex.tick(), "CLEANING")
        self.wait_for(lambda: self.arm.get_status()["result"] == "SUCCESS")
        self.assertEqual(self.driver.history, [
            "CLEAN_APPROACH", "CONTACT", "WIPE", "CLEAN_RETRACT", "HOME"])
        self.assertEqual(self.ex.tick(), "VERIFYING")

    def test_reset(self):
        self.build()
        task = command("EQ-01")
        self.assertTrue(self.arm.start(task))
        self.assertFalse(self.arm.start(command()))
        self.wait_for(lambda: self.arm.get_status()["result"] == "SUCCESS")
        self.assertEqual(self.driver.history, [
            "RESET_APPROACH", "PRESS", "RESET_RETRACT", "HOME"])
        self.assertFalse(self.arm.start(task))

    def test_abort(self):
        self.build()
        self.driver.sample = lambda: ("UNKNOWN", False)
        self.assertTrue(self.arm.start(command()))
        self.wait_for(lambda: self.driver.history)
        self.assertTrue(self.arm.abort())
        self.assertTrue(self.arm.abort())
        self.arm.close()
        self.assertEqual(self.driver.history, ["CLEAN_APPROACH"])
        self.assertFalse(self.arm.get_status()["arm_safe"])

    def test_timeout(self):
        self.build(work_timeout_sec=1)
        self.arm.start(command())
        self.clock.advance(2)
        self.wait_for(lambda: self.arm.get_status()["result"] == "FAILED")
        self.assertEqual(self.arm.get_status()["error"]["code"], "TIMEOUT")
        self.assertNotIn("HOME", self.driver.history)

    def test_invalid(self):
        self.build()
        for task in [command(mode="REAL"), dict(command(), error_code="E201"),
                     dict(command(), arg_string="EQ-01"), {}]:
            self.assertFalse(self.arm.start(task))
        with self.assertRaises(ValueError):
            PoseManager(self.driver).move_to_pose("UNKNOWN")
        limits = dict.fromkeys(JOINTS, (1, 3, 2))
        values = dict.fromkeys(JOINTS, 2)
        validate_pose(values, values, limits)
        for bad in (False, 0, 4):
            with self.assertRaises(ValueError):
                validate_pose(dict(values, base=bad), values, limits)
            with self.assertRaises(ValueError):
                validate_pose(values, dict(values, elbow=bad), limits)

    def test_feedback_failure(self):
        self.build()
        self.driver.sample = Mock(side_effect=IOError("lost"))
        self.wait_for(lambda: self.arm.get_status()["error"])
        self.assertFalse(self.arm.get_status()["arm_safe"])
        self.assertFalse(self.arm.start(command()))

    def test_real_blocked(self):
        self.assertFalse(self.build(execution_mode="REAL"))
        self.assertFalse(self.arm.start(command(mode="REAL")))
        self.assertFalse(any(m.endswith("TTLServo") for m in sys.modules))

    def test_sdk_errors(self):
        sdk = Mock(COMM_SUCCESS=0)
        ids = dict(zip(JOINTS, range(1, 5)))
        hw = HardwareDriver(sdk, ids)
        for response in [(0, -1, 0), (0, 0, 1), (-1, 0, 0),
                         (None, 0, 0), (2**32, 0, 0)]:
            sdk.packetHandler.read4ByteTxRx.return_value = response
            with self.assertRaises(IOError):
                hw.read_joints()
        with self.assertRaises(ValueError):
            HardwareDriver(sdk, dict(ids, elbow=5))
        with self.assertRaises(RuntimeError):
            hw.command("HOME")
