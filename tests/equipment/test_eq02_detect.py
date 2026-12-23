import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import tempfile

import cv2 as cv
import numpy as np

from equipment import eq02_detect as d


class IndicatorTest(unittest.TestCase):
    def test_hold_switch_and_cleanup(self):
        events = []

        class Lamp:
            def __init__(self, pin, initial_value):
                self.pin = pin
                events.append((pin, initial_value))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                events.append((self.pin, "closed"))

            def off(self):
                events.append((self.pin, False))

            def on(self):
                events.append((self.pin, True))

        with patch.dict("sys.modules", gpiozero=SimpleNamespace(LED=Lamp)):
            with self.assertRaises(KeyboardInterrupt), d.indicators() as show:
                for status in ("INVALID", "NORMAL", "NORMAL", "FAULT", "INVALID", "NORMAL"):
                    show(status)
                raise KeyboardInterrupt
        self.assertEqual(events, [
            (17, False), (27, False), (27, True), (27, False), (17, True),
            (17, False), (27, True), (27, False), (27, "closed"), (17, False), (17, "closed")])


class CameraBench(unittest.TestCase):
    def setUp(self):
        self.cfg = d.DEFAULT.copy()
        self.ref = np.full((720, 1280), 185, np.uint8)
        for x, y in np.random.default_rng(12).integers([40, 40], [1240, 680], (120, 2)):
            cv.rectangle(self.ref, (x, y), (x+12, y+12), 100, -1)
        self.frame = cv.cvtColor(self.ref, cv.COLOR_GRAY2BGR)

    def test_shift_then_marker(self):
        image = cv.warpAffine(self.frame, np.float32([[1, 0, 7], [0, 1, 18]]), (1280, 720))
        self.assertLess(d.measure(self.ref, image, self.cfg)[0], .5)
        cv.line(image, (320, 60), (960, 660), (20, 20, 20), 16)
        pct, mask, reason = d.measure(self.ref, image, self.cfg)
        self.assertEqual(reason, "OK")
        self.assertGreater(pct, 2)
        self.assertAlmostEqual(pct, 100*cv.countNonZero(mask)/mask.size)

    def test_pushed_housing(self):
        """The camera and its window move together, so everything behind the window shifts by any amount."""
        rng = np.random.default_rng(3)
        scene = cv.GaussianBlur(rng.integers(70, 200, (90, 160), np.uint8), (3, 3), 0)
        scene = cv.resize(scene, (1600, 900), interpolation=cv.INTER_CUBIC)
        view = lambda dx, dy: cv.cvtColor(scene[90+dy:810+dy, 160+dx:1440+dx], cv.COLOR_GRAY2BGR)
        ref = cv.cvtColor(view(0, 0), cv.COLOR_BGR2GRAY)
        cfg = dict(d.DEFAULT, fault=1.0)
        for shift in ((0, 0), (12, -5), (45, 10), (-80, 30), (110, -40)):
            clean = view(*shift)
            self.assertLess(d.measure(ref, clean, cfg)[0], .5, shift)
            cv.line(clean, (450, 200), (800, 500), (10, 10, 10), 22)
            cv.line(clean, (800, 200), (450, 500), (10, 10, 10), 22)
            self.assertGreater(d.measure(ref, clean, cfg)[0], 1, shift)
        other = cv.cvtColor(cv.rotate(scene, cv.ROTATE_180)[:720, :1280], cv.COLOR_GRAY2BGR)
        self.assertIsNone(d.measure(ref, other, cfg)[0])

    def test_invalid(self):
        for color in (0, 255):
            self.assertIsNone(d.measure(self.ref, np.full_like(self.frame, color), self.cfg)[0])
        self.frame[200:450, 400:650] = 10
        self.assertIsNone(d.measure(self.ref, self.frame, self.cfg)[0])
        with self.assertRaises(ValueError):
            d.region(dict(self.cfg, roi=[500, 0, 900, 720]))

    def test_parked_object_both_polarities(self):
        # A segmented surface with no solid 45x45 dark patch.
        for level in (35, 240):
            image = self.frame.copy()
            for x in range(400, 680, 20):
                image[420:590, x:x+17] = level
            pct, _, reason = d.measure(self.ref, image, self.cfg)
            self.assertIsNone(pct)
            self.assertIn(reason, ("BACKGROUND", "SCENE CHANGE"))

    def test_crossing_lines_are_a_stain(self):
        for x in (520, 560, 600):
            cv.ellipse(self.frame, (x, 450), (60, 150), 20, 0, 360, (20, 20, 20), 16)
        cv.ellipse(self.frame, (560, 450), (110, 60), 0, 0, 360, (20, 20, 20), 16)
        delta = np.abs(self.ref.astype(np.int16)-cv.cvtColor(self.frame, cv.COLOR_BGR2GRAY))
        dense = cv.blur(cv.inRange(delta, 25, 255), (80, 80)).max()/2.55
        self.assertGreater(dense, self.cfg["block_pct"])  # Was held as an object.
        pct, _, reason = d.measure(self.ref, self.frame, self.cfg)
        self.assertEqual(reason, "OK")
        self.assertGreater(pct, 2)

    def test_filled_drawing_is_a_stain_but_a_robot_is_not(self):
        ink = self.frame.copy()
        cv.ellipse(ink, (600, 300), (170, 220), 0, 0, 360, (20, 20, 20), 24)
        cv.circle(ink, (600, 260), 48, (15, 15, 15), -1)
        pct, _, reason = d.measure(self.ref, ink, self.cfg)
        self.assertEqual(reason, "OK")
        self.assertGreater(pct, 4)
        for size, stripe in ((160, 15), (90, 250)):  # Too thick, or dark with bright metal and cables on it.
            thing = self.frame.copy()
            thing[200:560, 600-size//2:600+size//2] = 15
            thing[200:560, 600-size//6:600+size//6] = stripe
            thing[330:420, 500:700] = stripe
            self.assertIsNone(d.measure(self.ref, thing, self.cfg)[0], size)

    def test_only_ink_in_the_middle_counts(self):
        cfg = dict(self.cfg, roi=[380, 25, 660, 670], center=[430, 130, 540, 400])
        edge = self.frame.copy()
        cv.line(edge, (400, 60), (400, 660), (20, 20, 20), 20)
        cv.line(edge, (430, 600), (1000, 600), (20, 20, 20), 20)
        self.assertLess(d.measure(self.ref, edge, cfg)[0], .5)
        self.assertGreater(d.measure(self.ref, edge, dict(cfg, center=None))[0], 2)
        cv.circle(edge, (700, 330), 45, (20, 20, 20), -1)
        self.assertGreater(d.measure(self.ref, edge, cfg)[0], 2)
        robot = self.frame.copy()
        robot[530:695, 500:800] = 15  # Only its lower part shows, outside the middle.
        self.assertIsNone(d.measure(self.ref, robot, cfg)[0])
        self.assertEqual(d.middle(dict(cfg, center=[0, 0, 100, 100])), d.middle(dict(cfg, center=None)))

    def test_wiping_in_front_of_a_robot(self):
        cfg, roi = self.cfg, d.region(self.cfg)
        ink = np.zeros((720, 1280), np.uint8)
        cv.line(ink, (450, 300), (900, 420), 255, 24)
        def shot(x, wiped=0, shift=0):
            image = self.ref.copy()
            image[80:700, x:x+150] = 15  # A dark robot behind the window.
            image[(ink != 0) & (np.arange(1280) >= wiped)] = 20
            return np.roll(image, shift, 1)[roi]
        def start():
            eraser = d.Eraser()
            eraser.remember(shot(1200), ink[roi], 8.0)
            return eraser
        eraser = start()
        for i in range(60):  # The robot moves but nobody wipes. A small push does not count as wiping.
            status, pct, _ = eraser.check(shot(400+i*8, shift=i % 7-3), "BACKGROUND", i*.1, cfg)
            self.assertEqual((status, pct), ("FAULT", 8.0))
        eraser, seen = start(), []
        for i in range(110):
            seen.append(eraser.check(shot(380+i*7, 450+i*8), "MOTION", i*.1, cfg))
        values = [s[1] for s in seen if s]
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertTrue(any(2 < v < 6 for v in values))
        self.assertEqual(seen[30][0], "FAULT")
        self.assertIn("NORMAL", [s[0] for s in seen if s])
        eraser = start()
        for i in range(60):  # Wiped, but a dark part never moved: not proven, so not clean.
            result = eraser.check(shot(600, 1280), "BACKGROUND", i*.1, cfg)
        self.assertEqual(result[0], "FAULT")
        self.assertGreater(result[1], 1)
        for i in range(60, 75):
            result = eraser.check(shot(1100, 1280), "BACKGROUND", i*.1, cfg)
        self.assertEqual(result[0], "NORMAL")
        for i in range(75, 140):
            result = eraser.check(shot(1100, 1280), "BACKGROUND", i*.1, cfg)
        self.assertIsNone(result)  # Clean is not repeated for ever while the window is covered.
        self.assertIsNone(start().check(shot(1200, 1280), "FROZEN", 1, cfg))

    def test_exposure_change_is_not_motion(self):
        guard, mask = d.SceneGuard(), np.zeros((670, 760), np.uint8)
        guard.check(self.frame, mask, 0, 1, self.cfg)
        brighter = cv.add(self.frame, (10, 10, 10, 0))
        self.assertEqual(guard.check(brighter, mask, 0, 1.1, dict(self.cfg, motion_drop=8)), "SETTLING")
        brighter[300:400, 500:600] = 90
        self.assertEqual(guard.check(brighter, mask, 0, 1.2, self.cfg), "MOTION")

    def test_slow_crossing_and_recheck(self):
        gate = d.Gate()
        cfg = self.cfg
        # One pixel per frame: adjacent changes are below the motion limit.
        def step(i, x=None, reason="OK"):
            img = self.frame.copy()
            mask = np.zeros(self.ref[d.region(cfg)].shape, np.uint8)
            if x is not None:
                img[310:330, x:x+600] = 15
                mask[285:305, x-280:x-280+600] = 255
            stamp = i / 12
            pct = 100*cv.countNonZero(mask)/mask.size
            return gate.update(pct, reason, stamp, stamp, i, cfg, img, mask)
        for i in range(20):
            step(i)
        self.assertEqual(gate.last, "NORMAL")
        reasons = set()
        for i in range(20, 80):
            valid, reason = step(i, 300+i)
            reasons.add(reason)
            self.assertFalse(valid)
            self.assertEqual(gate.last, "NORMAL")
        self.assertIn("MOTION", reasons)
        for i in range(80, 105):
            step(i)
        self.assertEqual(gate.last, "NORMAL")
        self.assertTrue(gate.trusted)
        for i in range(105, 130):
            step(i, 330)
        self.assertEqual(gate.last, "FAULT")
        for i in range(130, 155):
            self.assertFalse(step(i, reason="BACKGROUND")[0])
            self.assertEqual(gate.last, "FAULT")
        self.assertFalse(step(155)[0])
        for i in range(156, 180):
            step(i)
        self.assertEqual(gate.last, "NORMAL")
        self.assertTrue(gate.trusted)

    def test_marker_location_persistence(self):
        guard = d.SceneGuard()
        mask = np.zeros((670, 760), np.uint8)
        mask[100:130, 80:680] = 255
        guard.check(self.frame, mask, 3, 1, self.cfg)
        moved = np.roll(mask, 30, axis=0)
        self.assertEqual(guard.check(self.frame, moved, 3, 1.1, self.cfg), "MARK MOVING")

    def test_confirmation(self):
        gate = d.Gate()
        def step(t, value, key=None, reason="OK"):
            return gate.update(value, reason, t, t, t if key is None else key, self.cfg)[0]
        self.assertFalse(step(1, 1))
        self.assertIsNone(gate.last)
        for t in (2, 3, 4):
            step(t, 2)
        self.assertEqual(gate.last, "FAULT")
        self.assertTrue(step(5, 1))
        self.assertFalse(step(6, 0))
        self.assertFalse(step(7, 0))
        self.assertFalse(step(8, None, reason="TOOL"))
        self.assertEqual(gate.last, "FAULT")
        self.assertFalse(step(9, 0))
        self.assertFalse(step(10, 0, key=9))
        self.assertFalse(step(11, 0))
        self.assertFalse(step(12, 0))
        self.assertTrue(step(13, .5))
        self.assertEqual(gate.last, "NORMAL")
        self.assertFalse(step(13, .5))
        self.assertFalse(gate.update(0, "OK", 14, 19, 14, self.cfg)[0])

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean, dirty = root/"clean.png", root/"dirty.png"
            d.write_png(clean, self.frame)
            cv.line(self.frame, (400, 30), (810, 530), (0, 0, 0), 10)
            d.write_png(dirty, self.frame)
            d.compare([clean, dirty], root/"run", self.cfg)
            self.assertTrue((root/"run/02/result.png").exists())
            self.assertTrue((root/"run/measurements.csv").exists())
