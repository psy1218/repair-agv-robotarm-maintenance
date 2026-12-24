import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

import cv2 as cv
import numpy as np

from equipment import eq02_detect as d, eq02_stream as s


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.cfg = d.DEFAULT.copy()
        self.frame = np.full((720, 1280, 3), 180, np.uint8)
        self.mask = np.zeros((670, 760), np.uint8)
        self.result = dict(status="FAULT", reason="OK", last="FAULT", count=3, fps=12.0,
                           sensor_valid=True, contamination=3.7)
        self.server = s.Stream(0, ["127.0.0.1"], "127.0.0.1", time.monotonic)
        self.addCleanup(self.server.close)
        self.http = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        self.addCleanup(self.http.close)

    def get(self, path):
        self.http.request("GET", path)
        reply = self.http.getresponse()
        return reply, reply.read()

    def test_mask_position_and_roi(self):
        self.mask[300:400, 300:400] = 255
        image = cv.imdecode(np.frombuffer(s.render(self.frame, self.mask, self.cfg["roi"]), np.uint8), 1)
        self.assertEqual(image.shape, (360, 640, 3))
        blue, _, red = map(int, image[(25+350)//2, (280+350)//2])
        self.assertGreater(red-blue, 120)
        self.assertLess(abs(int(image[180, 20, 2])-180), 6)
        self.assertEqual(int(self.frame.min()), 180)

    def test_detail_pictures(self):
        self.mask[300:400, 300:400] = 255
        self.server.put(self.frame, self.mask, self.cfg, dict(self.result, measured=True, motion_pct=.1), time.monotonic())
        reply, body = self.get("/detail?after=-1")
        info = json.loads(reply.getheader("X-Frame"))
        image = cv.imdecode(np.frombuffer(body, np.uint8), 1)
        self.assertEqual((reply.status, len(info["tiles"]), image.shape), (200, 4, (720, 1280, 3)))

        def at(tile, x, y):
            left, top, wide, high = info["tiles"][tile]
            return list(map(int, image[top+int(y/670*high), left+int(x/760*wide)]))
        self.assertGreater(min(at(2, 350, 350)), 240)
        self.assertLess(max(at(2, 100, 100)), 15)
        self.assertGreater(at(3, 350, 350)[2]-at(3, 350, 350)[0], 120)
        self.assertLess(abs(at(1, 350, 350)[2]-180), 6)
        self.server.put(self.frame, self.mask*0, self.cfg, dict(self.result, measured=False), time.monotonic())
        self.assertEqual(self.get("/detail?after=1")[0].status, 200)

    def test_only_newest_frame(self):
        for i in range(5):
            self.server.put(self.frame, self.mask, self.cfg, self.result, time.monotonic()-.05)
        reply, body = self.get("/frame?after=-1")
        info = json.loads(reply.getheader("X-Frame"))
        self.assertEqual((reply.status, info["seq"], info["pct"], info["confirm"]), (200, 5, 3.7, 3))
        self.assertGreaterEqual(info["age"], .05)
        self.assertEqual(body[:2], b"\xff\xd8")
        self.assertEqual(self.get("/frame?after=5")[0].status, 204)

    def test_invalid_value_is_not_zero(self):
        result = dict(self.result, sensor_valid=False, reason="MOTION", status="INVALID")
        del result["contamination"]
        self.server.put(self.frame, self.mask, self.cfg, result, time.monotonic())
        self.assertIsNone(json.loads(self.get("/frame")[0].getheader("X-Frame"))["pct"])

    def test_rejects(self):
        self.assertEqual(self.get("/other")[0].status, 404)
        self.assertEqual(self.get("/frame?after=x")[0].status, 400)
        self.server.allow = {"192.0.2.1"}
        self.assertEqual(self.get("/frame")[0].status, 403)


class ControlTest(unittest.TestCase):
    """The real detector loop with a fake camera and window."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        scene = np.full((720, 1280, 3), 185, np.uint8)
        for x, y in np.random.default_rng(12).integers([40, 40], [1240, 680], (120, 2)):
            cv.rectangle(scene, (int(x), int(y)), (int(x)+12, int(y)+12), (100,)*3, -1)
        self.quit = False

        def camera(inbox, stop):
            i = 0
            while not stop.is_set():
                i += 1
                frame = scene.copy()
                frame[300, 300] = i % 250
                if inbox.empty():
                    inbox.put((frame, dict(SensorTimestamp=int(time.monotonic()*1e9))))
                time.sleep(.03)

        patches = [mock.patch.object(d, "stream", camera),
                   mock.patch.object(time, "CLOCK_BOOTTIME", 7, create=True),
                   mock.patch.object(time, "clock_gettime", lambda _: time.monotonic(), create=True),
                   mock.patch.object(cv, "waitKey", lambda _: ord("q") if self.quit else 255)]
        patches += [mock.patch.object(cv, name, lambda *_: None)
                    for name in ("namedWindow", "resizeWindow", "imshow", "destroyAllWindows")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.server = s.Stream(0, ["127.0.0.1"], "127.0.0.1", time.monotonic, self.folder/"reference.png")
        self.addCleanup(self.server.close)
        self.loop = threading.Thread(target=d.live, args=(self.folder, d.DEFAULT.copy(), self.server))
        self.loop.start()
        self.addCleanup(self.end)

    def end(self):
        self.quit = True
        self.loop.join(5)

    def call(self, method, path, data=None):
        link = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        link.request(method, path, json.dumps(data) if data else None)
        reply = link.getresponse()
        body = reply.read()
        link.close()
        return reply, body

    def ask(self, action, value=None):
        return json.loads(self.call("POST", "/control", dict(action=action, value=value))[1])["answer"]

    def info(self):
        return json.loads(self.call("GET", "/frame")[0].getheader("X-Frame"))

    def test_settings_from_display(self):
        self.assertEqual(self.call("GET", "/reference")[0].status, 404)
        self.assertEqual(self.ask("hold", True), "OK")
        self.assertEqual(self.ask("reference"), "TOOL")
        self.assertEqual(self.ask("hold", False), "OK")
        self.assertEqual(self.ask("reference"), "OK")
        self.assertEqual(self.call("GET", "/reference")[1][:2], b"\xff\xd8")
        self.assertEqual(self.ask("reference"), "OK")
        self.assertTrue((self.folder/"reference-previous.png").exists())
        self.assertEqual(self.ask("drop", 30), "OK")
        self.assertEqual(self.ask("roi", [300, 50, 600, 500]), "OK")
        for action, value in (("drop", 0), ("drop", True), ("roi", [900, 0, 600, 500]), ("roi", [1]),
                              ("method", "x"), ("hold", 1), ("quit", None)):
            self.assertEqual(self.ask(action, value), "BAD VALUE", (action, value))
        self.assertEqual(self.ask("save"), "OK")
        self.assertTrue(list(self.folder.glob("*Z/original.png")))
        saved = json.loads((self.folder/"config.json").read_text(encoding="utf8"))
        self.assertEqual((saved["drop"], saved["roi"]), (30, [300, 50, 600, 500]))
        time.sleep(.3)
        info = self.info()
        self.assertEqual((info["setup"]["drop"], info["setup"]["hold"]), (30, False))
        self.assertRegex(info["setup"]["reference"], r"^\d\d-\d\d \d\d:\d\d$")
        # Settling shows a live value while the verdict is still held.
        self.assertFalse(info["sensor_valid"])
        self.assertIsNotNone(info["live_pct"])

    def test_camera_failure_is_an_error_exit(self):
        self.end()
        with mock.patch.object(d, "stream", lambda inbox, stop: inbox.put(RuntimeError("busy"))):
            with self.assertRaises(SystemExit) as caught:
                d.live(self.folder, d.DEFAULT.copy())
        self.assertEqual(caught.exception.code, 1)

    def test_rejected_and_expired(self):
        self.assertEqual(self.call("POST", "/other", dict(action="hold"))[0].status, 400)
        self.server.allow = set()
        self.assertEqual(self.call("POST", "/control", dict(action="hold"))[0].status, 403)
        self.end()
        command = s.Command("hold", True)
        self.assertEqual(self.server.ask(command, .05), "TIMEOUT")
        ran = []
        self.server.serve(lambda *a: ran.append(a))
        self.assertEqual(ran, [])


if __name__ == "__main__":
    unittest.main()
