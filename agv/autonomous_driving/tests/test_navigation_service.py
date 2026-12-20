import os
import sys
import threading
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import navigation_service as ns  # noqa: E402
import working_area as wa  # noqa: E402
from test_working_area import CFG, BLUE, GREEN, RED, patch, solid  # noqa: E402


class FakeMotors(object):
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()

    def set_motors(self, l, r):
        with self.lock:
            self.calls.append(("set", l, r))

    def stop(self):
        with self.lock:
            self.calls.append(("stop",))

    def last(self):
        with self.lock:
            return self.calls[-1] if self.calls else None


def frames(color_seq):
    """color_seq: [(색 또는 None, 프레임 수), ...] 를 순서대로 돌려주는 frame_source."""
    items = []
    for color, n in color_seq:
        img = solid(0) if color is None else patch(solid(0), color, 100, 150, 60, 40)
        items.extend([img] * n)
    state = {"i": 0}

    def source():
        i = min(state["i"], len(items) - 1)  # 끝나면 마지막 프레임 반복
        state["i"] += 1
        return items[i]
    return source


FAST = {"period_s": 0.001, "confirm_frames": 3, "timeout_s": 3.0, "settle_s": 0.05}


def make(source, follower=lambda f: (0.2, 0.2), config=None):
    motors = FakeMotors()
    cfg = dict(FAST)
    if config:
        cfg.update(config)
    svc = ns.NavigationService(motors, source, follower, CFG, cfg)
    svc.initialize()
    return svc, motors


def wait_for(svc, states, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if svc.get_status()["state"] in states:
            return True
        time.sleep(0.005)
    return False


class NavigationTests(unittest.TestCase):
    def test_arrives_and_docks(self):
        svc, motors = make(frames([(None, 5), (BLUE, 20)]))
        self.assertTrue(svc.navigate_to("EQ-02"))
        self.assertTrue(wait_for(svc, (ns.DOCKED,)))
        st = svc.get_status()
        self.assertEqual(st["current_area"], "EQ-02")
        self.assertTrue(st["docking_confirmed"])
        self.assertTrue(svc.is_docked())
        self.assertEqual(motors.last(), ("stop",))

    def test_intermediate_area_ignored(self):
        svc, motors = make(frames([(None, 3), (RED, 10), (None, 3), (BLUE, 20)]))
        svc.navigate_to("EQ-02")
        self.assertTrue(wait_for(svc, (ns.DOCKED,)))
        self.assertEqual(svc.get_status()["current_area"], "EQ-02")
        # EQ-01 을 지나는 동안 한 번도 정지하지 않았어야 한다(마지막 stop 전까지 set 만)
        before_last_stop = motors.calls[:-1]
        stops_before = [c for c in before_last_stop if c[0] == "stop"]
        # initialize 의 stop 1번만 허용
        self.assertEqual(len(stops_before), 1)

    def test_unknown_destination_rejected(self):
        svc, _ = make(frames([(None, 5)]))
        self.assertFalse(svc.navigate_to("EQ-99"))
        st = svc.get_status()
        self.assertEqual(st["state"], ns.IDLE)
        self.assertIn("unsupported", st["error"])

    def test_not_initialized_rejected(self):
        svc = ns.NavigationService(FakeMotors(), frames([(None, 1)]), lambda f: (0, 0), CFG, FAST)
        self.assertFalse(svc.navigate_to("EQ-01"))

    def test_busy_rejected(self):
        svc, _ = make(frames([(None, 100000)]), config={"timeout_s": 5})
        self.assertTrue(svc.navigate_to("EQ-01"))
        self.assertFalse(svc.navigate_to("EQ-02"))
        self.assertIn("busy", svc.get_status()["error"])
        svc.abort()

    def test_abort_stops_motors(self):
        svc, motors = make(frames([(None, 100000)]), config={"timeout_s": 5})
        svc.navigate_to("EQ-01")
        time.sleep(0.05)
        svc.abort()
        self.assertEqual(svc.get_status()["state"], ns.ABORTED)
        self.assertEqual(motors.last(), ("stop",))
        n = len(motors.calls)
        time.sleep(0.05)
        self.assertEqual(len(motors.calls), n)  # abort 뒤에 모터 명령이 더 나가지 않는다

    def test_stop_then_retry(self):
        svc, motors = make(frames([(None, 30), (RED, 30)]), config={"timeout_s": 5})
        svc.navigate_to("EQ-01")
        svc.stop()
        self.assertEqual(svc.get_status()["state"], ns.STOPPED)
        self.assertTrue(svc.navigate_to("EQ-01"))
        self.assertTrue(wait_for(svc, (ns.DOCKED,)))

    def test_timeout_fails_and_stops(self):
        svc, motors = make(frames([(None, 100000)]), config={"timeout_s": 0.1})
        svc.navigate_to("EQ-02")
        self.assertTrue(wait_for(svc, (ns.FAILED,)))
        self.assertIn("timeout", svc.get_status()["error"])
        self.assertEqual(motors.last(), ("stop",))

    def test_camera_error_fails_and_stops(self):
        calls = {"n": 0}

        def bad_source():
            calls["n"] += 1
            if calls["n"] > 3:
                raise IOError("camera lost")
            return solid(0)
        svc, motors = make(bad_source)
        svc.navigate_to("EQ-01")
        self.assertTrue(wait_for(svc, (ns.FAILED,)))
        self.assertIn("camera lost", svc.get_status()["error"])
        self.assertEqual(motors.last(), ("stop",))

    def test_none_frame_fails(self):
        svc, motors = make(lambda: None)
        svc.navigate_to("EQ-01")
        self.assertTrue(wait_for(svc, (ns.FAILED,)))
        self.assertEqual(motors.last(), ("stop",))

    def test_motor_error_fails(self):
        class BadMotors(FakeMotors):
            def set_motors(self, l, r):
                raise IOError("motor bus error")
        motors = BadMotors()
        svc = ns.NavigationService(motors, frames([(None, 100)]), lambda f: (0.2, 0.2), CFG, FAST)
        svc.initialize()
        svc.navigate_to("EQ-01")
        self.assertTrue(wait_for(svc, (ns.FAILED,)))
        self.assertIn("motor bus error", svc.get_status()["error"])

    def test_output_clipped(self):
        svc, motors = make(frames([(None, 50), (BLUE, 20)]), follower=lambda f: (5.0, -5.0))
        svc.navigate_to("EQ-02")
        self.assertTrue(wait_for(svc, (ns.DOCKED,)))
        sets = [c for c in motors.calls if c[0] == "set"]
        self.assertTrue(sets)
        self.assertTrue(all(abs(c[1]) <= 0.4 and abs(c[2]) <= 0.4 for c in sets))

    def test_is_stopped_needs_settle_time(self):
        svc, _ = make(frames([(None, 100000)]), config={"settle_s": 0.2, "timeout_s": 5})
        svc.navigate_to("EQ-01")
        time.sleep(0.03)
        self.assertFalse(svc.is_stopped())
        svc.stop()
        self.assertFalse(svc.is_stopped())
        time.sleep(0.25)
        self.assertTrue(svc.is_stopped())

    def test_ignore_area_accepted_and_not_arrival(self):
        YELLOW = (0, 220, 220)
        cfg = {"min_area_px": CFG["min_area_px"], "roi": CFG["roi"],
               "areas": dict(CFG["areas"])}
        cfg["areas"]["_YELLOW"] = {"ranges": [[[20, 100, 60], [35, 255, 255]]]}
        motors = FakeMotors()
        svc = ns.NavigationService(
            motors, frames([(None, 3), (YELLOW, 15), (None, 3), (BLUE, 20)]),
            lambda f: (0.2, 0.2), cfg, FAST)
        svc.initialize()
        svc.navigate_to("EQ-02")
        self.assertTrue(wait_for(svc, (ns.DOCKED,)))
        self.assertEqual(svc.get_status()["current_area"], "EQ-02")
        self.assertFalse(svc.navigate_to("_YELLOW"))  # 무시용은 목적지 불가

    def test_unknown_non_ignore_area_rejected(self):
        cfg = {"min_area_px": 400, "roi": [0.4, 1.0], "areas": dict(CFG["areas"])}
        cfg["areas"]["PURPLE"] = {"ranges": [[[125, 50, 50], [135, 255, 255]]]}
        svc = ns.NavigationService(FakeMotors(), frames([(None, 1)]), lambda f: (0, 0), cfg, FAST)
        with self.assertRaises(ValueError):
            svc.initialize()

    def test_initialize_requires_all_areas(self):
        partial = {"min_area_px": 400, "roi": [0.4, 1.0],
                   "areas": {"HOME": CFG["areas"]["HOME"]}}
        svc = ns.NavigationService(FakeMotors(), frames([(None, 1)]), lambda f: (0, 0), partial, FAST)
        with self.assertRaises(ValueError):
            svc.initialize()


if __name__ == "__main__":
    unittest.main()
