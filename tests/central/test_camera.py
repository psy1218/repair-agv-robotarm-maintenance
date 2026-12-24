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
from central import camera, camera_log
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
        self.server.paths.append(self.path.split("?")[0])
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
        self.server.asked, self.server.answer, self.server.paths = [], "OK", []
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
        self.window.camera_detail_feed.close()
        self.server.shutdown()
        self.server.server_close()
        self.window.close()
        self.live.log.db.close()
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
                         ("감시 중", "창 앞이 비면 자동 판정", None, camera.BLUE))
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
        self.spin(lambda: self.live.card()["note"] == "청소 후 자동 재검사")
        self.assertIn("EQ-02 E202", self.window.touch.warning()[0])
        self.assertEqual((self.live.photos[0][2], self.live.photos[1]), (4.5, None))
        self.server.info.update(info, status="NORMAL", last="NORMAL", pct=.2)
        self.spin(lambda: self.live.photos[1])
        self.assertEqual(self.live.photos[1][2], .2)
        self.assertEqual(factory.look("EQ-02")["word"], "정상")
        self.demo.start("clean")  # A mock fault is still visible, and labelled.
        with mock.patch.object(self.demo.model, "active", None):
            self.assertEqual((factory.look("EQ-02")["word"], factory.look("EQ-02")["extra"]), ("고장", "모의 E202"))
        self.assertEqual(self.demo.model.active["equipment_id"], "EQ-02")
        self.assertEqual((factory.look("EQ-02")["word"], factory.look("EQ-02")["extra"]), ("정상", "확인 중"))
        self.assertIn("AGV가 작업을 마치면 완료", self.window.touch.warning()[0])
        self.assertEqual(self.demo.model.equipment["EQ-02"]["status"], "FAULT")  # Shown only, not decided.
        self.assertNotEqual(self.demo.model.stage, "COMPLETED")
        self.server.info.update(sensor_valid=False, reason="BACKGROUND", pct=None, status="INVALID")
        self.spin(lambda: self.feed.latest[1]["reason"] == "BACKGROUND")
        self.assertEqual(factory.look("EQ-02")["word"], "정상")  # The AGV passes by: same as the green lamp.
        self.server.info.update(info, status="FAULT", last="FAULT", pct=3.0)
        self.spin(lambda: self.feed.latest[1]["last"] == "FAULT")
        self.assertEqual(factory.look("EQ-02")["word"], "고장")
        self.assertIn("EQ-02 E202 처리 중", self.window.touch.warning()[0])
        files = sorted((self.media/"photos").glob("*.jpg"))
        with mock.patch.object(camera, "boot_id", return_value="next boot"):
            self.assertEqual(camera.Photos(self.media/"photos").pair, [None, None])
        self.assertEqual((len(files), sorted((self.media/"photos").glob("*.jpg"))), (2, files))
        again = camera.Photos(self.media/"photos")
        self.assertEqual([p[2] for p in again.pair], [4.5, .2])
        self.window.touch.pictures["EQ-02"].grab()

    def test_fault_log(self):
        self.spin(lambda: self.live.log.current)
        self.assertEqual(self.live.log.stats()["faults"], 1)
        fault, clean = dict(self.server.info), dict(self.server.info, status="NORMAL", last="NORMAL", pct=.2)
        self.server.info.update(sensor_valid=False, reason="UNSTABLE", pct=None)
        self.spin(lambda: self.feed.latest[1]["reason"] == "UNSTABLE")
        self.assertIsNotNone(self.live.log.current)  # A covered window is not a recovery.
        self.server.info.update(clean)
        self.spin(lambda: self.live.log.current is None)
        row = self.live.log.rows()[0]
        self.assertEqual((row["state"], row["peak"], row["after"]), ("RECOVERED", 3.7, .2))
        touch = self.window.touch
        self.window.refresh()
        text = touch.history.toPlainText()
        for word in ("복구", "카메라 실측", "최고 오염 3.7%", "사진 보기"):
            self.assertIn(word, text)
        self.assertEqual(self.demo.model.history(), [])  # The task database is untouched.
        touch.history.anchorClicked.emit(QtCore.QUrl(str(row["id"])))
        page = self.window.camera_past
        self.assertTrue(page.isVisible() and not any(p.isNull() for p in page.pictures))
        page.grab()
        at = QtCore.QPointF(5, 5)
        self.app.sendEvent(page, QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, at, at, QtCore.Qt.LeftButton,
                                                   QtCore.Qt.NoButton, QtCore.Qt.NoModifier))
        self.assertTrue(touch.tabs.isVisible() and not page.isVisible())

    def test_fault_log_rules(self):
        path = self.media/"log.sqlite"
        def step(log, now, status, pct, **setup):
            log.see(dict(status=status, last=status, sensor_valid=True, reason="OK", pct=pct, setup=setup), now)
        log = camera_log.Log(path, "boot 1")
        step(log, 0, "FAULT", 3, drop=35)
        step(log, .5, "FAULT", 5, drop=35)
        step(log, 1, "FAULT", 4, drop=35)
        step(log, 20, "NORMAL", .1, drop=35)
        step(log, 30, "FAULT", 3, drop=35)
        step(log, 55, "NORMAL", .1, drop=50)  # Less sensitive, not cleaned.
        self.assertEqual([(r["state"], r["peak"], r["seconds"]) for r in log.rows()], [("CHANGED", 3, 25), ("RECOVERED", 5, 20)])
        self.assertEqual((log.stats()["faults"], log.stats()["seconds"]), (2, 20))
        step(log, 60, "FAULT", 3)
        log.restart_average()
        self.assertEqual((log.stats()["faults"], log.stats()["seconds"], len(log.rows())), (3, None, 3))
        step(log, 80, "NORMAL", .1)  # Still open at the reset, so it is the first of the new average.
        self.assertEqual(log.stats()["seconds"], 20)
        step(log, 100, "FAULT", 3)
        log.db.close()
        log = camera_log.Log(path, "boot 1")  # Program restart: the same fault goes on.
        step(log, 5, "FAULT", 3)
        self.assertEqual(log.stats()["faults"], 4)
        step(log, 9000, "NORMAL", .1)  # Nobody timed it while the program was closed.
        self.assertEqual((log.rows()[0]["state"], log.rows()[0]["seconds"], log.stats()["seconds"]), ("LOST", None, 20))
        step(log, 9010, "FAULT", 3)
        step(log, 9100, "NORMAL", .1)  # Camera away for longer than GAP.
        self.assertEqual(log.rows()[0]["state"], "LOST")
        step(log, 9110, "FAULT", 3)
        log.see(dict(status="INVALID", last=None, sensor_valid=False, reason="UNSTABLE", pct=None), 9111)
        step(log, 9112, "NORMAL", .1)  # Camera program restarted.
        self.assertEqual((log.rows()[0]["state"], log.stats()["seconds"]), ("LOST", 20))
        # Rows of older versions are corrected once and kept.
        log.db.execute("UPDATE alarms SET state='RECOVERED', seconds=9132 WHERE id=?", (log.rows()[0]["id"],))
        log.db.execute("PRAGMA user_version=0")
        count = len(log.rows())
        step(log, 9113, "FAULT", 3)
        log.db.close()
        log = camera_log.Log(path, "boot 1")
        self.assertEqual((len(log.rows()), log.rows()[1]["state"], log.stats()["seconds"]), (count+1, "LOST", 20))
        log.db.close()
        log = camera_log.Log(path, "boot 2")
        self.assertEqual((log.current, log.rows()[0]["state"], log.stats()["seconds"]), (None, "LOST", 20))
        log.db.execute("PRAGMA query_only=1")  # As a full card: an old row must not become the current fault.
        step(log, 10, "FAULT", 3)
        self.assertIsNone(log.current)
        log.db.close()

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

    def test_detail_page(self):
        self.server.info.update(tiles=[[0, 0, 320, 180], [320, 0, 200, 180], [0, 180, 200, 180], [320, 180, 200, 180]],
                                measured=True, motion_pct=.1)
        page = self.window.camera_detail
        self.spin(lambda: self.server.seq > 5)
        self.assertNotIn("/detail", self.server.paths)
        self.window.detail_button.click()
        self.spin(lambda: page.feed.latest)
        page.grab()
        self.assertTrue(page.isVisible() and not self.window.touch.tabs.isVisible())

        def tap(at):
            self.app.sendEvent(page, QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, at, at, QtCore.Qt.LeftButton,
                                                       QtCore.Qt.NoButton, QtCore.Qt.NoModifier))
        tap(page.zones[2].center())
        self.assertEqual(page.large, 2)
        page.grab()
        tap(page.zones[0].center())
        self.assertIsNone(page.large)
        tap(page.back_area.center())
        self.assertTrue(self.window.touch.tabs.isVisible())
        time.sleep(.3)
        self.server.paths.clear()
        self.spin(lambda: len(self.server.paths) > 5)
        self.assertNotIn("/detail", self.server.paths)  # Closed again: no extra load.

    def test_wording_stays_still(self):
        steady, seen = camera.Steady(), []
        def see(reason, at):
            return steady.see(dict(reason=reason, sensor_valid=reason == "OK"), at)
        for i in range(140):  # 14 s of reasons that change on every frame.
            seen.append(see(("UNSTABLE", "BACKGROUND", "UNSTABLE", "MOTION")[i % 4], i/10))
        self.assertEqual({state for state, _ in seen}, {"WAIT"})
        self.assertLessEqual(sum(a[1] != b[1] for a, b in zip(seen, seen[1:])), 4)
        self.assertEqual(see("OK", 14), ("OK", None))
        self.assertEqual(see("TOOL", 14.1)[0], "TOOL")
        # A parked object is work, however long. Only a lasting mismatch asks for service.
        self.assertEqual({see("BACKGROUND", 20+i/2)[0] for i in range(300)}, {"WAIT"})
        states = [see("UNSTABLE", 200+i/2)[0] for i in range(140)]
        self.assertEqual((states[100], states[-1]), ("WAIT", "SERVICE"))
        self.assertEqual(see("MOTION", 270)[0], "SERVICE")
        self.assertEqual(see("OK", 271)[0], "OK")

    def test_operating_states(self):
        base = dict(self.server.info, sensor_valid=False, status="INVALID", pct=None)
        def card(**change):
            return camera.reading((None, dict(base, **change), 10), 10.1)
        waiting = card(last="NORMAL", reason="UNSTABLE", shown="WAIT")
        self.assertEqual((waiting["word"], waiting["fault"], waiting["value"]), ("감시 중", False, None))
        # An object in front must not clear an open fault.
        for reason in ("BACKGROUND", "UNSTABLE", "SERVICE", "BAND"):
            held = card(last="FAULT", shown=reason)
            self.assertEqual((held["word"], held["fault"]), ("고장", True))
        self.assertEqual(card(last="NORMAL", shown="BAND")["word"], "주의")
        self.assertEqual(card(last=None, shown="SERVICE")["word"], "점검 필요")
        self.assertEqual(card(last="FAULT", shown="TOOL")["word"], "검사 일시정지")

    def test_a_person_in_view_keeps_the_last_normal(self):
        held = camera.Held()
        clean = dict(self.server.info, sensor_valid=True, status="NORMAL", last="NORMAL", reason="OK", pct=.2)
        person = dict(clean, sensor_valid=False, status="INVALID", reason="TRACK LOST", pct=None)
        self.assertIsNone(held.see(person, 0))  # Never confirmed here, so nothing to keep.
        at = held.see(clean, 1)
        self.assertEqual(held.see(person, 30), at)
        self.assertIsNone(held.see(person, 32))
        held.see(clean, 610)
        self.assertIsNone(held.see(dict(person, last=None), 611))
        self.assertIsNone(held.see(person, 612))
        for shown, word in (("WAIT", "정상"), ("SERVICE", "정상"), ("TOOL", "검사 일시정지"), ("BAND", "주의")):
            card = camera.reading((None, dict(person, shown=shown, held=at), 10), 10.1)
            self.assertEqual((card["word"], card["fault"]), (word, False))
        self.assertEqual(camera.reading((None, dict(person, shown="WAIT", held=at, last="FAULT"), 10), 10.1)["word"], "고장")
        self.server.info.update(clean)
        self.spin(lambda: self.live.card()["word"] == "정상")
        self.assertIsNone(self.live.card()["held"])
        self.server.info.update(person)
        self.spin(lambda: self.live.card()["held"])
        self.assertEqual((self.live.card()["word"], self.live.card()["value"]), ("정상", None))
        self.assertIn("확인", self.window.touch.factory.look("EQ-02")["extra"])
        self.window.grab()

    def test_person_confirms_an_unjudged_window(self):
        button = self.window.confirm_button
        self.spin(lambda: self.live.log.current)
        self.assertFalse(button.isVisible())
        self.live.confirm()
        self.assertIsNone(self.live.checked)  # Never over an open fault.
        faults = self.live.log.stats()["faults"]
        self.server.info.update(sensor_valid=False, last="NORMAL", status="INVALID", reason="NO ANCHORS", pct=None)
        self.spin(button.isVisible)
        self.assertEqual(self.live.card()["word"], "점검 필요")
        button.click()
        card = self.live.card()
        self.assertEqual((card["word"], card["color"], card["fault"]), ("이상 없음", camera.BLUE, False))
        self.spin(lambda: not button.isVisible())
        self.window.grab()
        row = self.live.log.rows()[0]
        self.assertEqual((row["state"], self.live.log.stats()["faults"]), ("CHECKED", faults))
        self.assertIn("관리자 확인", self.window.touch.history.toPlainText())
        self.window.camera_past.open(row["id"])
        self.assertFalse(self.window.camera_past.pictures[0].isNull())
        self.window.camera_past.grab()
        self.live.checked = self.live.checked[0]-601, self.live.checked[1]
        self.assertEqual(self.live.card()["word"], "점검 필요")
        self.live.checked = time.monotonic(), "14:20"
        self.server.info.update(sensor_valid=True, last="NORMAL", status="NORMAL", reason="OK", pct=.2)
        self.spin(lambda: self.live.checked is None)
        self.assertEqual(self.live.card()["word"], "정상")

    def test_verdict(self):
        info = dict(self.server.info, sensor_valid=False, reason="BACKGROUND", last="NORMAL")
        self.assertEqual(camera.verdict(info), ("감시 중", camera.BLUE))
        self.assertEqual(camera.verdict(dict(info, last="FAULT")), ("청소 후 자동 재검사", camera.RED))
        self.assertEqual(camera.verdict(self.server.info), ("오염 확정", camera.RED))
