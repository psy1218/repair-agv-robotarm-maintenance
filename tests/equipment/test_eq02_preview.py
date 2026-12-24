from argparse import Namespace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from equipment import eq02_preview as preview


class PreviewTest(unittest.TestCase):
    def setUp(self):
        self.image = np.full((720, 1280, 3), (12, 34, 56), np.uint8)
        self.cam = Mock()
        self.cam.camera_controls = {"FrameDurationLimits": (10000, 50000, None)}
        self.req = self.cam.capture_request.return_value
        self.req.get_metadata.return_value = {"SensorTimestamp": 123}
        self.req.make_array.return_value = self.image

    def test_info_does_not_start(self):
        self.cam.camera_controls = {}
        preview.run(self.cam, Namespace(info=True))
        self.cam.start.assert_not_called()
        self.cam.set_controls.assert_not_called()

    def test_repeated_frame(self):
        with self.assertRaises(RuntimeError):
            preview.capture(self.cam, 123)
        self.req.release.assert_called_once()

    def test_upside_down_camera(self):
        self.image[0, 0] = 200  # Top left on the sensor is bottom right in the room.
        with patch.object(preview, "UPSIDE_DOWN", True):
            turned, _ = preview.capture(self.cam, None)
        self.assertEqual((turned[719, 1279].tolist(), turned[0, 0].tolist()), ([200]*3, [12, 34, 56]))
        self.assertTrue(turned.flags["C_CONTIGUOUS"])
        with patch.object(preview, "UPSIDE_DOWN", False):
            np.testing.assert_array_equal(preview.capture(self.cam, None)[0], self.image)

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            args = Namespace(info=False, once=True, bridge=65, out=Path(folder))
            preview.run(self.cam, args)
            self.cam.set_controls.assert_called_once_with({"FrameDurationLimits": (33333, 33333)})
            self.req.release.assert_called_once()
            dest, = args.out.iterdir()
            info = json.loads((dest / "metadata.json").read_text())
            self.assertEqual((info["SensorTimestamp"], info["bridge_mm"]), (123, 65))
            actual = cv2.imdecode(np.frombuffer((dest / "original.png").read_bytes(),
                                                np.uint8), cv2.IMREAD_COLOR)
            np.testing.assert_array_equal(actual, self.image)

    def test_preview_keys(self):
        self.req.get_metadata.side_effect = [{"SensorTimestamp": i} for i in (1, 2)]
        with tempfile.TemporaryDirectory() as folder, patch.object(cv2, "namedWindow"), \
                patch.object(cv2, "resizeWindow"), patch.object(cv2, "imshow"), \
                patch.object(cv2, "waitKey", side_effect=[ord("s"), ord("q")]):
            args = Namespace(info=False, once=False, bridge=None, out=Path(folder))
            preview.run(self.cam, args)
            self.assertEqual(len(list(args.out.glob("*/original.png"))), 1)
            self.assertEqual(self.req.release.call_count, 2)
            self.assertEqual(self.image[0, 0].tolist(), [12, 34, 56])
