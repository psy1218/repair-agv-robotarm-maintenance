import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from central import camera
from central.dashboard import QtCore, QtGui, QtWidgets
from central.demo import Demo, DemoWindow


def jpeg():
    image = QtGui.QImage(640, 360, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#30c060"))
    data = QtCore.QBuffer()
    data.open(QtCore.QIODevice.WriteOnly)
    image.save(data, "JPG")
    return bytes(data.data())


class Source(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        time.sleep(.02)
        if self.server.quiet:
            self.send_response(204)
            self.end_headers()
            return
        self.server.seq += 1
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.server.body)))
        self.send_header("X-Frame", json.dumps(dict(self.server.info, seq=self.server.seq, age=.04, hold=.02)))
        self.end_headers()
        self.wfile.write(self.server.body)

    def do_POST(self):
        self.server.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        body = json.dumps(dict(answer=self.server.answer)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class CameraTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Source)
        self.server.daemon_threads = True
        self.server.asked, self.server.answer = [], "OK"
        self.server.seq, self.server.quiet, self.server.body = 0, False, jpeg()
        self.server.info = dict(status="FAULT", last="FAULT", reason="OK", sensor_valid=True,
                                pct=3.7, count=3, confirm=3, fps=15)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.demo = Demo()
        self.window = DemoWindow(self.demo)
        self.window.resize(800, 480)
        self.window.touch.open("EQ-02")
        self.window.show()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.media = Path(folder.name)
        patch = mock.patch.object(camera, "MEDIA", self.media)
        patch.start()
        self.addCleanup(patch.stop)
        self.feed = camera.attach(self.window, f"127.0.0.1:{self.server.server_port}")
        self.live = self.window.touch.pictures["EQ-02"].live

    def tearDown(self):
        self.feed.close()
        self.server.shutdown()
        self.server.server_close()
        self.window.close()
        self.demo.model.db.close()

    def spin(self, check, limit=4):
        end = time.monotonic()+limit
        while time.monotonic() < end and not check():
            self.app.processEvents()
            time.sleep(.005)
        self.assertTrue(check())

    def test_live_then_silent_then_back(self):
        middle = lambda: self.live.grab().toImage().pixelColor(self.live.width()//2, 90)
        self.spin(lambda: self.server.seq > 10 and middle().green() > 150)
        self.assertLess(time.monotonic()-self.feed.latest[2], .6)
        before = (len(self.demo.model.log), self.demo.model.active)
        self.server.quiet = True
        self.spin(lambda: time.monotonic()-self.feed.latest[2] > camera.STALE)
        self.assertLess(middle().green(), 90)
        self.assertEqual(before, (len(self.demo.model.log), self.demo.model.active))
        self.server.quiet = False
        self.spin(lambda: middle().green() > 150)

    def test_tap_enlarges(self):
        small = self.live.width()
        self.live.clicked.emit()
        self.assertGreater(self.live.width(), small)
        self.live.clicked.emit()
        self.assertEqual(self.live.width(), small)

    def test_broken_image_is_not_shown(self):
        self.spin(lambda: self.feed.latest)
        self.server.body = b"broken"
        self.spin(lambda: not self.feed.linked)

    def test_left_card_uses_camera_only(self):
        self.spin(lambda: self.live.samples)
        card = self.live.card()
        self.assertEqual((card["word"], card["value"], card["fault"]), ("고장", 3.7, True))
        self.assertEqual(self.demo.model.equipment["EQ-02"]["status"], "NORMAL")
        self.assertIsNone(self.demo.model.active)
        self.assertEqual(self.live.samples[0][1:], (3.7, True))
        info = dict(self.server.info, sensor_valid=False, reason="MOTION", pct=None, last="NORMAL")
        held = camera.reading((None, info, 10), 10.1)
        self.assertEqual((held["word"], held["note"], held["value"], held["color"]),
                         ("판정 보류", "움직임 감지", None, camera.GOLD))
        for lost in (camera.reading(None, 10), camera.reading((None, self.server.info, 8), 10)):
            self.assertEqual((lost["word"], lost["value"], lost["fault"]), ("카메라 끊김", None, False))

    def test_cleaning_photos_and_factory(self):
        info = dict(self.server.info, reason="OK")
        self.spin(lambda: self.live.photos[0])
        factory = self.window.touch.factory
        self.window.refresh()
        self.assertEqual((factory.look("EQ-02")["word"], factory.look("EQ-02")["extra"]), ("고장", "오염 3.7%"))
        self.assertIn("EQ-02 E202 카메라 감지", self.window.touch.alert.text())
        self.server.info.update(pct=4.5)
        self.spin(lambda: self.live.photos[0][2] == 4.5)
        self.server.info.update(pct=2.4)  # Half wiped: the dirtiest picture stays.
        self.spin(lambda: self.feed.latest[1]["pct"] == 2.4)
        self.server.info.update(sensor_valid=False, reason="BACKGROUND", pct=None, status="INVALID")
        self.spin(lambda: self.live.card()["word"] == "판정 보류")
        self.assertEqual((self.live.photos[0][2], self.live.photos[1]), (4.5, None))
        self.server.info.update(info, status="NORMAL", last="NORMAL", pct=.2)
        self.spin(lambda: self.live.photos[1])
        self.assertEqual(self.live.photos[1][2], .2)
        self.assertEqual(factory.look("EQ-02")["word"], "정상")
        self.demo.start("clean")  # A mock fault is still visible, and labelled.
        self.assertEqual((factory.look("EQ-02")["word"], factory.look("EQ-02")["extra"]), ("고장", "모의 E202"))
        again = camera.Photos(self.media/"photos")
        self.assertEqual([p[2] for p in again.pair], [4.5, .2])
        self.window.touch.pictures["EQ-02"].grab()

    def press(self, page, word):
        """Touch the drawn button whose label is found by painting the page."""
        seen, original = {}, page.button
        page.button = lambda x, y, w, h, text, *a, **k: (seen.setdefault(text, []).append((x+w/2, y+h/2)),
                                                          original(x, y, w, h, text, *a, **k))
        page.grab()
        page.button = original
        at = QtCore.QPointF(*seen[word][0])
        for kind, buttons in ((QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton),
                              (QtCore.QEvent.MouseButtonRelease, QtCore.Qt.NoButton)):
            self.app.sendEvent(page, QtGui.QMouseEvent(kind, at, at, QtCore.Qt.LeftButton, buttons, QtCore.Qt.NoModifier))

    def test_settings_page(self):
        page = self.window.camera_page
        self.window.camera_button.click()
        self.assertTrue(page.isVisible() and not self.window.touch.tabs.isVisible())
        self.spin(lambda: self.feed.latest)
        self.press(page, "저장")
        self.assertEqual(self.server.asked, [])  # The old camera program has no settings.
        self.server.info["setup"] = dict(roi=[280, 25, 760, 670], drop=35, method="aligned", hold=False,
                                         fault=2.0, recover=.5, reference="12-22 20:15")
        self.spin(page.setup)

        def touch(word, expected):
            count = len(self.server.asked)
            self.press(page, word)
            self.spin(lambda: len(self.server.asked) > count and not page.busy)
            self.assertEqual(self.server.asked[-1], expected)
        touch("+", dict(action="drop", value=30))
        touch("–", dict(action="drop", value=40))
        touch("저장", dict(action="save", value=None))
        self.press(page, "다시 찍기")
        self.assertEqual((page.mode, len(self.server.asked)), ("confirm", 3))
        self.press(page, "취소")
        self.assertEqual((page.mode, len(self.server.asked)), ("list", 3))
        self.press(page, "다시 찍기")
        touch("새 기준으로 저장", dict(action="reference", value=None))
        self.press(page, "영역 바꾸기")
        page.grab()
        page.corner = page.picture.topLeft()
        page.choose_area(page.picture.center())
        page.corner = None
        touch("적용", dict(action="roi", value=[0, 0, 640, 360]))
        self.server.answer = "BAD VALUE"
        touch("저장", dict(action="save", value=None))
        self.assertEqual(page.notice, (camera.ANSWERS["BAD VALUE"], camera.RED))
        self.press(page, "‹  설비 2")
        self.assertTrue(self.window.touch.tabs.isVisible() and not page.isVisible())

    def test_verdict(self):
        info = dict(last="FAULT", reason="BACKGROUND", sensor_valid=False, status="INVALID")
        self.assertEqual(camera.verdict(info), ("보류: 창 앞 물체 감지", camera.GOLD))
        self.assertEqual(camera.verdict(dict(info, reason="CHECK", count=2, confirm=3))[0], "확인 중 2/3")
        self.assertEqual(camera.verdict(self.server.info), ("오염 확정", camera.RED))


if __name__ == "__main__":
    unittest.main()
