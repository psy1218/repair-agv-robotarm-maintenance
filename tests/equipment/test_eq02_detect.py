import unittest
from pathlib import Path
import tempfile

import cv2 as cv
import numpy as np

from equipment import eq02_detect as d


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
