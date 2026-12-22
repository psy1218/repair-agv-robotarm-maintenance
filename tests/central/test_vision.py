import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HAS_CV = all(importlib.util.find_spec(name) for name in ("cv2", "numpy"))
HAS_QT = any(importlib.util.find_spec(name) for name in ("PySide2", "PySide6"))
if HAS_CV:
    import cv2
    import numpy as np
    from central.vision import inputs
    from central.vision.analyzer import Analyzer

CONFIG = Path("central/vision/example.json")


@unittest.skipUnless(HAS_CV, "optional OpenCV and NumPy required")
class Vision(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(CONFIG.read_text())
        self.ref = inputs.mock_reference()
        self.analyzer = Analyzer(self.ref, self.cfg)
        self.n = 0

    def observe(self, width=0, shift=0, blocked=False):
        self.n += 1
        frame = inputs.synthetic(width, self.n, shift)
        return self.analyzer.observe(frame, self.n / 4, self.n / 4, blocked)

    def series(self, width, count=3):
        return [self.observe(width).state for _ in range(count)]

    def test_cycle(self):
        self.assertEqual(self.series(0), ["INVALID", "INVALID", "NORMAL"])
        self.assertEqual(self.series(32), ["INVALID", "INVALID", "FAULT"])
        mark = self.observe(32)
        self.assertEqual(mark.dark_pct, 20)
        self.assertAlmostEqual(mark.mean_change, 33, delta=2)
        self.assertEqual(self.series(0), ["INVALID", "INVALID", "NORMAL"])

    def test_persistent_and_partial(self):
        self.series(32)
        self.assertEqual(self.series(32, 8), ["FAULT"] * 8)
        self.assertEqual(self.series(10), ["FAULT"] * 3)
        self.assertEqual(self.series(4)[-1], "NORMAL")
        self.assertEqual(self.series(10), ["NORMAL"] * 3)

    def test_unknown_band_and_interruption(self):
        self.assertEqual(self.series(10), ["INVALID"] * 3)
        self.series(0, 2)
        self.assertEqual(self.observe(0, blocked=True).reason, "TOOL")
        self.assertEqual(self.series(0), ["INVALID", "INVALID", "NORMAL"])

    def test_shadows_and_occlusion(self):
        self.series(32)
        self.assertEqual(self.observe(96).reason, "OCCLUSION")
        self.assertFalse(self.observe(10).valid)
        shadow = self.ref.copy()
        shadow[:, 50:60] = 20
        self.assertEqual(self.analyzer.observe(shadow, 2, 2).reason, "BORDER")
        bright = self.ref.copy()
        bright[60:160, 100:180] = 255
        self.assertEqual(self.analyzer.observe(bright, 3, 3).reason, "OCCLUSION")

    def test_lighting(self):
        self.series(0)
        small = self.observe(0, -20)
        self.assertEqual(small.dark_pct, 0)
        self.assertAlmostEqual(small.light_shift, -20, delta=1)
        self.assertEqual(self.observe(0, -60).reason, "LIGHT")
        self.assertEqual(self.observe(0, 55).reason, "LIGHT")
        self.assertEqual(self.series(32)[-1], "FAULT")

    def test_old_reused_and_frozen(self):
        read = self.analyzer.observe
        self.assertEqual(read(self.ref, 0, 2).reason, "STALE")
        self.assertEqual(read(self.ref, 5, 4).reason, "STALE")
        read(self.ref, 6, 6)
        self.assertEqual(read(self.ref, 6, 6.1).reason, "REPLAY")
        self.assertEqual(read(self.ref.copy(), 7, 7).reason, "FROZEN")
        self.assertEqual(read(None, 8, 8).reason, "NO_FRAME")
        self.assertEqual(read(self.ref[1:], 9, 9).reason, "SIZE")
        read(inputs.synthetic(32, 4), 10, 10)
        self.assertEqual(read(self.ref.copy(), 11, 11).reason, "REPLAY")

    def test_gap_resets_count(self):
        self.series(32, 2)
        self.n += 8
        self.assertEqual(self.series(32), ["INVALID", "INVALID", "FAULT"])

    def test_reference_and_roi(self):
        for change in (dict(roi=[0, 0, 20, 20]), dict(recover_pct=12), dict(confirm=0)):
            with self.assertRaises(ValueError):
                Analyzer(self.ref, dict(self.cfg, **change))
        with self.assertRaises(ValueError):
            Analyzer(np.zeros_like(self.ref), self.cfg)
        a = Analyzer(self.ref, dict(self.cfg, roi=[125, 60, 75, 80]))
        self.assertEqual(a.observe(inputs.synthetic(32, 1), 1, 1).dark_pct, 0)

    def test_saved(self):
        with tempfile.TemporaryDirectory() as path:
            for i, width in enumerate([0] * 3 + [32] * 3 + [0] * 3):
                ok, encoded = cv2.imencode(".png", inputs.synthetic(width, i))
                self.assertTrue(ok)
                (Path(path) / f"{i}.png").write_bytes(encoded.tobytes())
            results = [self.analyzer.observe(img, ts, time.perf_counter(), block).state
                       for img, ts, block in inputs.saved(path)]
            self.assertEqual(results[2::3], ["NORMAL", "FAULT", "NORMAL"])

    def test_mock_picamera_metadata_and_release(self):
        cam = Mock()
        req = cam.capture_request.return_value
        req.make_array.return_value = self.ref
        req.get_metadata.return_value = {"SensorTimestamp": 1230000000}
        stream = inputs.camera((280, 240), {}, factory=lambda: cam)
        image, timestamp, _ = next(stream)
        self.assertEqual(timestamp, 1.23)
        self.assertFalse(np.shares_memory(image, self.ref))
        req.release.assert_called_once()
        stream.close()
        cam.close.assert_called_once()

    def test_local_capture_files(self):
        from central.vision.collect import record
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "trial"
            record(inputs.mock(), folder, 3, 1, time.perf_counter, 0)
            self.assertEqual(len(list(inputs.saved(folder))), 3)
            self.assertEqual(len((folder / "timestamps.csv").read_text().splitlines()), 4)
            with self.assertRaises(FileExistsError):
                record(inputs.mock(), folder, 3, 1, time.perf_counter, 0)
            with self.assertRaises(ValueError):
                record(iter([(self.ref, 1, False)]), Path(tmp) / "stale", 1, 1, lambda: 3)

    @unittest.skipUnless(HAS_QT, "Qt required")
    def test_camera_failure_and_watchdog(self):
        from central.vision.panel import Worker
        args = SimpleNamespace(vision="picamera2", vision_config=CONFIG, reference="test")
        worker = Worker(args)
        with patch.object(inputs, "load", return_value=self.ref), patch.object(
                inputs, "camera", side_effect=OSError("camera offline")):
            worker.run()
        self.assertIn("INVALID · OSError", worker.describe(0))
        worker.latest = (1, self.observe(), None)
        self.assertIn("STALE", worker.describe(3))

    @unittest.skipUnless(HAS_QT, "Qt required")
    def test_panel_isolated(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from central.dashboard import QtWidgets
        from central.demo import Demo, DemoWindow
        from central.vision.panel import attach
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        demo = Demo()
        self.addCleanup(demo.model.db.close)
        window = DemoWindow(demo)
        self.addCleanup(window.close)
        worker = attach(window, SimpleNamespace(vision="mock", vision_config=CONFIG))
        self.addCleanup(worker.stop.set)
        deadline = time.monotonic() + 3
        while worker.latest is None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        self.assertIsNotNone(worker.latest)
        self.assertIsNone(worker.latest[2])
        window.findChild(QtWidgets.QCheckBox).setChecked(True)
        window.timer.timeout.emit()
        self.assertTrue(any("INVALID · TOOL" in label.text() for label in
                            window.findChildren(QtWidgets.QLabel)))
        self.assertFalse(demo.model.queue)
        self.assertIsNone(demo.model.active)
        self.assertEqual(demo.model.equipment["EQ-02"]["status"], "NORMAL")
