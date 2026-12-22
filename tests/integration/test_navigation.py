import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from agv.mqtt_client import agv_status, on_disconnect
from agv.task_executor import TaskExecutor
from common.protocol import calibrated, profile
from simulator.agv_simulator import Arm, Clock, Navigation
from simulator.scenario_runner import command, config, scenario


class Integration(unittest.TestCase):
    def setUp(self):
        self.cfg, self.clock = config(), Clock()
        self.nav = Navigation(self.cfg, self.clock)
        self.arm = Arm(self.clock)
        self.build()

    def build(self):
        self.ex = TaskExecutor(self.cfg, self.nav, self.arm, self.clock)
        self.ex.set_connected(True)

    def begin(self):
        self.assertTrue(self.ex.dispatch(command()))

    def dock(self):
        self.begin()
        self.nav.dock()
        self.assertEqual(self.ex.tick(), "SETTLING")

    def advance(self, *steps):
        for step in steps:
            self.clock.advance(step)
            self.nav.frame()
            self.ex.tick()
        return self.ex.state

    def work(self):
        self.dock()
        self.assertEqual(self.advance(.25, .25, .25, .25), "WORK_READY")
        self.assertEqual(self.ex.tick(), "CLEANING")

    def test_NAV_I01(self):
        self.begin()
        self.assertEqual(self.nav.get_status()["state"], "NAVIGATING")
        self.assertFalse(self.nav.navigate_to("EQ-01")["accepted"])
        self.assertFalse(self.nav.navigate_to("UNKNOWN")["accepted"])

    def test_NAV_I02(self):
        self.begin()
        self.ex.stop()
        self.assertGreater(self.nav.stops, 0)
        self.assertFalse(self.nav.is_stopped())
        self.assertEqual(self.ex.state, "ABORTED")

    def test_NAV_I03(self):
        self.begin()
        self.ex.abort()
        self.assertIsNone(self.nav.get_status()["navigation_id"])
        self.assertFalse(self.ex.dispatch(command()))

    def test_NAV_I04(self):
        self.begin()
        self.nav.frame(state="ARRIVED", current_area="EQ-02")
        self.assertEqual(self.advance(.5, .5), "ARRIVED")
        self.assertEqual(self.arm.starts, 0)

    def test_NAV_I05(self):
        self.dock()
        self.nav.frame(base_stopped=False)
        self.assertEqual(self.advance(.5, .5), "DOCKING")

    def test_NAV_I06(self):
        self.dock()
        self.assertEqual(self.advance(.3, .3, .3), "SETTLING")

    def test_NAV_I07(self):
        self.work()
        self.assertEqual(self.arm.starts, 1)

    def test_NAV_I08(self):
        self.dock()
        self.advance(.5)
        self.nav.frame(motion_command="MOVE")
        self.nav.dock()
        self.assertEqual(self.advance(.25, .25), "SETTLING")
        self.assertEqual(self.advance(.5, .25), "WORK_READY")

    def test_NAV_I09(self):
        self.dock()
        self.nav.frame(current_area="EQ-01")
        self.assertEqual(self.advance(.5, .5), "DOCKING")
        self.nav.frame(target_area="EQ-01")
        self.assertEqual(self.ex.tick(), "FAILED")

    def test_NAV_I10(self):
        self.dock()
        self.nav.frame(navigation_id="old")
        self.assertEqual(self.ex.tick(), "FAILED")

    def test_NAV_I11(self):
        self.work()
        self.assertFalse(self.ex.manual_move(lambda: self.fail("move")))
        self.assertEqual(self.arm.aborts, 1)

    def test_NAV_I12(self):
        self.arm.s.pop("arm_safe")
        self.assertFalse(self.ex.dispatch(command()))
        self.assertFalse(self.ex.manual_move(lambda: True))

    def test_NAV_I13(self):
        self.work()
        self.clock.advance(.51)
        self.assertFalse(self.nav.is_stopped())
        self.assertEqual(self.ex.tick(), "FAILED")
        self.assertEqual(self.arm.aborts, 1)

    def test_NAV_I14(self):
        self.cfg["execution_mode"] = "REAL"
        self.cfg["docking"]["calibrated"] = self.cfg["arm"]["calibrated"] = True
        self.build()
        self.assertFalse(calibrated(self.cfg, "EQ-02"))
        self.assertFalse(self.ex.dispatch(command(mode="REAL")))
        self.assertEqual(self.nav.get_status()["state"], "IDLE")

    def test_NAV_I15(self):
        self.assertIs(profile(self.cfg, "EQ-01"), profile(self.cfg, "EQ-02"))
        for target, action in [("EQ-01", "RESETTING"), ("EQ-02", "CLEANING")]:
            self.assertEqual(scenario(target)[-5:], ["WORK_READY", action, "VERIFYING",
                                                    "COMPLETED", "IDLE"])

    def test_NAV_I16(self):
        c = self.cfg
        c["execution_mode"] = "REAL"
        c["arm"].update(calibrated=True, home_pose=dict(base=1, shoulder=1, elbow=1, gripper=1))
        c["docking"].update(calibrated=True, target_distance_cm=1)
        for key in c["docking"]["tolerance"]:
            c["docking"]["tolerance"][key] = 1
        c["equipment"]["EQ-01"].update(target_height_cm=1, target_lateral_offset_cm=0,
                                       contact_offset_cm=0)
        self.build()
        self.assertTrue(calibrated(c, "EQ-01"))
        self.assertFalse(self.ex.dispatch(command("EQ-01", "REAL")))
        self.assertEqual(self.nav.get_status()["state"], "IDLE")

    def test_NAV_I17(self):
        self.work()
        self.nav.frame(docking_confirmed=False)
        self.assertEqual(self.ex.tick(), "FAILED")
        self.assertEqual(self.arm.aborts, 1)
        self.assertEqual(self.ex.owner, "LOCKED")

    def test_NAV_I18(self):
        gate = Barrier(2)

        def submit(target):
            gate.wait(timeout=2)
            return self.ex.dispatch(command(target))

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(submit, ("EQ-01", "EQ-02")))
        self.assertEqual(sum(results), 1)
        self.assertEqual(self.ex.owner, "NAV")

    def test_unverified(self):
        self.dock()
        self.nav.frame(stop_confirmation_method="UNVERIFIED")
        self.assertEqual(self.advance(.5, .5, .5), "DOCKING")

    def test_next_task(self):
        self.work()
        old = self.ex.nav_id
        self.arm.s.update(busy=False, arm_safe=True, result="SUCCESS")
        self.assertEqual(self.ex.tick(), "VERIFYING")
        self.assertTrue(self.ex.verified("test-EQ-02", "EQ-02", True))
        self.assertFalse(self.ex.dispatch(command()))
        self.assertTrue(self.ex.dispatch(command("EQ-01")))
        self.assertNotEqual(self.ex.nav_id, old)
        self.assertFalse(self.nav.is_docked())

    def test_manual_expiry(self):
        self.assertTrue(self.ex.manual_move(lambda: True))
        self.assertFalse(self.ex.dispatch(command()))
        self.advance(.25)
        self.assertEqual(self.nav.get_status()["state"], "STOPPING")
        self.assertFalse(self.ex.dispatch(command()))
        self.nav.frame(state="STOPPED", base_stopped=True)
        self.ex.tick()
        self.begin()

    def test_disconnect(self):
        self.work()
        on_disconnect(self.ex)
        self.ex.set_connected(True)
        self.assertEqual(self.ex.tick(), "FAILED")

    def test_missed_updates(self):
        self.dock()
        self.assertEqual(self.advance(.6), "FAILED")

    def test_interlock_between_grant_and_start(self):
        self.dock()
        self.assertEqual(self.advance(.5, .5), "WORK_READY")
        self.nav.frame(base_stopped=False)
        self.assertEqual(self.ex.tick(), "FAILED")
        self.assertEqual(self.arm.starts, 0)

    def test_arm_busy_auto_request(self):
        self.work()
        self.assertFalse(self.ex.dispatch(command("EQ-01")))
        self.assertEqual(self.ex.state, "ABORTED")

    def test_profile_override(self):
        self.cfg["docking"]["shared_profile"] = False
        self.cfg["equipment"]["EQ-01"]["docking"] = {"calibrated": False}
        self.assertIs(profile(self.cfg, "EQ-01"), self.cfg["equipment"]["EQ-01"]["docking"])
        self.assertFalse(calibrated(self.cfg, "EQ-02"))

    def test_configurable(self):
        self.cfg["docking"]["settle_time_sec"] = .25
        self.build()
        self.dock()
        self.assertEqual(agv_status(self.ex)["state"], "DOCKING")
        self.assertEqual(self.advance(.25), "WORK_READY")

    def test_central_only(self):
        self.work()
        self.arm.s.update(busy=False, arm_safe=True, result="SUCCESS")
        self.assertEqual(self.ex.tick(), "VERIFYING")
        self.assertFalse(self.ex.verified("old", "EQ-02", True))
        self.assertFalse(self.ex.verified("test-EQ-02", "EQ-02", False))
        self.assertEqual(self.ex.state, "UNRESOLVED")
        self.assertEqual(agv_status(self.ex)["state"], "FAILED")
