import json
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import working_area as wa  # noqa: E402


def solid(bgr, size=(240, 320)):
    img = np.zeros((size[0], size[1], 3), np.uint8)
    img[:] = (200, 200, 200)  # 회색 바닥
    return img


def patch(img, bgr, x, y, w, h):
    img[y:y + h, x:x + w] = bgr
    return img


CFG = {
    "min_area_px": 400,
    "roi": [0.4, 1.0],
    "areas": {
        "HOME": {"ranges": [[[40, 80, 60], [80, 255, 255]]]},
        "EQ-01": {"ranges": [[[0, 100, 60], [10, 255, 255]], [[170, 100, 60], [180, 255, 255]]]},
        "EQ-02": {"ranges": [[[100, 100, 60], [130, 255, 255]]]},
    },
}
GREEN = (0, 200, 0)
RED = (0, 0, 220)
BLUE = (220, 0, 0)


class DetectTests(unittest.TestCase):
    def test_each_color_detected(self):
        for bgr, expected in ((GREEN, "HOME"), (RED, "EQ-01"), (BLUE, "EQ-02")):
            img = patch(solid(0), bgr, 100, 150, 60, 40)
            self.assertEqual(wa.best_area(wa.detect(img, CFG)), expected)

    def test_red_at_both_hue_ends(self):
        # Hue 3(0쪽)와 Hue 176(180쪽) 모두 EQ-01로 잡혀야 한다
        for hue in (3, 176):
            hsv = np.zeros((240, 320, 3), np.uint8)
            hsv[:] = (0, 0, 200)
            hsv[150:190, 100:160] = (hue, 220, 220)
            img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
            self.assertEqual(wa.best_area(wa.detect(img, CFG)), "EQ-01")

    def test_small_blob_rejected(self):
        img = patch(solid(0), RED, 100, 150, 10, 10)
        self.assertIsNone(wa.best_area(wa.detect(img, CFG)))

    def test_outside_roi_ignored(self):
        img = patch(solid(0), RED, 100, 5, 60, 40)  # 위쪽(ROI 밖)
        self.assertIsNone(wa.best_area(wa.detect(img, CFG)))

    def test_bbox_in_frame_coordinates(self):
        img = patch(solid(0), BLUE, 100, 150, 60, 40)
        r = wa.detect(img, CFG)["EQ-02"]
        x, y, w, h = r["bbox"]
        self.assertTrue(95 <= x <= 105 and 145 <= y <= 155)


class ConfirmTests(unittest.TestCase):
    def setUp(self):
        self.on = patch(solid(0), RED, 100, 150, 60, 40)
        self.off = solid(0)

    def test_requires_consecutive_frames(self):
        f = wa.ConfirmFilter(["HOME", "EQ-01", "EQ-02"], need_frames=3)
        r_on = wa.detect(self.on, CFG)
        self.assertIsNone(f.update(r_on))
        self.assertIsNone(f.update(r_on))
        self.assertEqual(f.update(r_on), "EQ-01")

    def test_gap_resets_count(self):
        f = wa.ConfirmFilter(["EQ-01"], need_frames=3)
        r_on, r_off = wa.detect(self.on, CFG), wa.detect(self.off, CFG)
        f.update(r_on)
        f.update(r_on)
        f.update(r_off)
        self.assertIsNone(f.update(r_on))
        self.assertIsNone(f.update(r_on))
        self.assertEqual(f.update(r_on), "EQ-01")

    def test_other_area_restarts_count(self):
        f = wa.ConfirmFilter(["EQ-01", "EQ-02"], need_frames=2)
        r_red = wa.detect(self.on, CFG)
        r_blue = wa.detect(patch(solid(0), BLUE, 100, 150, 60, 40), CFG)
        f.update(r_red)
        self.assertIsNone(f.update(r_blue))
        self.assertEqual(f.update(r_blue), "EQ-02")


class ConfigTests(unittest.TestCase):
    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "hsv.json")
            wa.save_config(CFG, p)
            self.assertEqual(wa.load_config(p)["areas"], CFG["areas"])

    def test_missing_file_gives_empty_areas(self):
        self.assertEqual(wa.load_config("/nonexistent/x.json")["areas"], {})

    def test_invalid_range_rejected(self):
        bad = json.loads(json.dumps(CFG))
        bad["areas"]["HOME"]["ranges"] = [[[90, 0, 0], [40, 255, 255]]]
        with self.assertRaises(ValueError):
            wa.validate_config(bad)


class SuggestTests(unittest.TestCase):
    def test_suggested_range_detects_sample(self):
        img = patch(solid(0), GREEN, 100, 150, 60, 40)
        ranges = wa.suggest_range(img, (105, 155, 50, 30))
        cfg = {"min_area_px": 400, "roi": [0.4, 1.0], "areas": {"HOME": {"ranges": ranges}}}
        self.assertEqual(wa.best_area(wa.detect(img, cfg)), "HOME")

    def test_red_suggests_two_ranges(self):
        hsv = np.zeros((240, 320, 3), np.uint8)
        hsv[:] = (0, 0, 200)
        hsv[150:190, 100:130] = (3, 220, 220)
        hsv[150:190, 130:160] = (176, 220, 220)
        img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        ranges = wa.suggest_range(img, (100, 150, 60, 40))
        self.assertEqual(len(ranges), 2)
        cfg = {"min_area_px": 400, "roi": [0.4, 1.0], "areas": {"EQ-01": {"ranges": ranges}}}
        self.assertEqual(wa.best_area(wa.detect(img, cfg)), "EQ-01")


if __name__ == "__main__":
    unittest.main()
