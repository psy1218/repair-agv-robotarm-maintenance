import importlib.util
import json
import os
import unittest
from http.client import HTTPConnection

from simulator.agv_simulator import Clock


@unittest.skipUnless(any(importlib.util.find_spec(p) for p in ("PySide6", "PySide2")), "Qt required")
class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from central.dashboard import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        from central.demo import Demo, DemoWindow, QtWidgets
        self.demo = Demo()
        self.m = self.demo.model
        self.addCleanup(self.m.db.close)
        self.clock = Clock()
        start = self.m.utc()
        self.m.clock = self.clock
        self.m.utc = lambda: start + self.clock()
        self.window = DemoWindow(self.demo)
        self.addCleanup(self.window.close)
        self.window.timer.stop()
        self.window.pulse.stop()
        self.buttons = {b.text(): b for b in self.window.findChildren(QtWidgets.QPushButton)}

    def click(self, key):
        self.buttons[key].click()
        self.window.refresh()

    def step(self, n=1):
        for _ in range(n):
            self.clock.advance(1.2)
            self.demo.step()
            self.window.refresh()

    def test_auto(self):
        self.click("동시 고장")
        self.assertEqual(self.m.active["equipment_id"], "EQ-01")
        self.assertEqual(self.m.queue[0]["equipment_id"], "EQ-02")
        self.step(6)
        self.assertEqual(self.m.stage, "VERIFYING")
        self.step()
        self.assertIsNotNone(self.m.wait_idle_until)
        self.step(9)
        self.assertEqual(self.m.db.execute("SELECT COUNT(*) FROM events WHERE state='COMPLETED'").fetchone()[0], 2)
        self.assertTrue(self.m.ready())

    def test_failures(self):
        self.click("ACK 누락")
        self.step(5)
        self.assertEqual(self.m.control, "HOLD")
        self.click("복구 실패")
        self.step(16)
        self.assertTrue(any("VERIFY submitted" in line for line in self.m.log))
        self.assertEqual(self.m.db.execute("SELECT COUNT(*) FROM events WHERE state='FAILED'").fetchone()[0], 2)
        self.click("연결 끊기")
        self.assertFalse(self.m.connected)
        self.click("초기화")
        self.assertTrue(self.m.ready())

    def test_sources(self):
        self.click("RETAIN")
        self.assertEqual(self.m.sensor_source("EQ-02"), "RETAIN")
        self.assertFalse(self.m.active)
        self.click("센서 무효")
        self.assertFalse(self.m.equipment["EQ-02"]["sensor_valid"])
        self.click("상태 만료")
        self.step(10)
        self.assertEqual(self.m.sensor_source("EQ-02"), "STALE")

    def test_controls(self):
        self.click("수동")
        for direction in ("FORWARD", "BACKWARD", "LEFT", "RIGHT"):
            self.window.touch.pad.press(direction)
            self.window.touch.pad.release()
            self.window.refresh()
            self.assertIn(direction + " submitted", self.m.log[-2])
            self.assertIn("STOP submitted", self.m.log[-1])
            self.step()
        self.click("자동")
        self.assertEqual(self.m.control, "AUTO")
        for key in ("E201", "E202"):
            self.click(key)
            self.assertTrue(self.m.active)
            self.click("STOP")
            self.assertEqual(self.m.control, "HOLD")
            self.assertFalse(self.m.active)

    def test_touch_and_history(self):
        self.window.resize(800, 480)
        self.window.show()
        self.app.processEvents()
        self.assertLessEqual(self.window.minimumSizeHint().height(), 480)
        self.assertGreaterEqual(self.buttons["STOP"].height(), 44)
        self.click("작업 실패")
        self.step(6)
        row = self.m.history()[0]
        self.assertEqual((row["action"], row["state"], row["reason"]),
                         ("CLEAN", "FAILED", "Mock task failed"))
        self.assertGreater(row["seconds"], 0)
        self.assertIn(row["task"], self.window.touch.history.toPlainText())
        self.click("E201")
        self.click("AGV 단절")
        self.assertEqual(self.m.history()[0]["state"], "ABORTED")
        self.assertFalse(self.m.ready())

    def test_detail_pages(self):
        touch = self.window.touch
        self.window.resize(800, 480)
        self.window.show()
        self.click("E201")
        for target in ("EQ-01", "EQ-02"):
            touch.tabs.setCurrentIndex(0)
            touch.open(target)
            self.assertIs(touch.tabs.currentWidget(), touch.details[target])
            self.app.processEvents()
        self.step(8)
        self.assertIn("AGV 명령 수락", self.window.events.toPlainText())
        self.assertEqual([touch.tabs.tabText(i) for i in range(touch.tabs.count())],
                         ["공장 관제", "설비 1", "설비 2", "구역 맵", "수동 제어", "작업 이력", "상세 신호", "모의 시험"])
        stats = self.m.stats()
        self.assertEqual((stats["done"], stats["rate"]), (1, 100))
        self.assertIsNotNone(stats["seconds"])
        rows = len(self.m.history())
        from unittest import mock
        for answer in (False, True):
            with mock.patch.object(type(touch), "sure", return_value=answer):
                touch.restart.click()
            self.assertEqual(self.m.stats()["seconds"] is None, answer)
        self.assertEqual((self.m.stats()["done"], len(self.m.history())), (1, rows))
        self.assertGreater(len(touch.samples["EQ-02"]), 1)

    def test_live_fault_buttons(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from central.dashboard import Dashboard, Signals
        from central.mock_devices import MockDevices
        window = Dashboard(self.m, Signals())
        self.addCleanup(window.close)
        window.timer.stop()
        pipe = Mock()
        cfg = dict(self.m.cfg, external=[])
        devices = MockDevices(window, cfg, lambda port: SimpleNamespace(stdin=pipe))
        devices.fault("EQ-01")
        pipe.write.assert_called_once_with("fault EQ-01\n")
        self.click("E201")
        devices.fault("EQ-01")
        devices.scenario("both")
        self.assertEqual(pipe.write.call_count, 1)
        devices.fault("EQ-02")
        self.assertEqual(pipe.write.call_count, 2)
        for change in (dict(host="10.0.0.2"), dict(execution_mode="REAL")):
            with self.assertRaises(ValueError):
                MockDevices(window, dict(cfg, **change), Mock())

    def test_real_equipment_button_asks_the_board(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from central.dashboard import Dashboard, Signals
        from central.mock_devices import MockDevices
        window = Dashboard(self.m, Signals())
        self.addCleanup(window.close)
        window.timer.stop()
        asked = []
        pipe = Mock()
        devices = MockDevices(window, dict(self.m.cfg),
                              lambda *args: asked.append(args) or SimpleNamespace(stdin=pipe))
        self.assertEqual(asked, [(1883, ["EQ-01"])])
        notes = {b.text(): b.note for b in devices.faults.values()}
        self.assertEqual(notes, {"설비 1 고장": "실물 보드", "설비 2 고장": "모의 신호"})
        button = devices.faults["EQ-01"]
        devices.tell = Mock()
        board = self.m.equipment["EQ-01"]
        button.click()
        pipe.write.assert_called_once_with("fault EQ-01\n")
        board["status"] = "FAULT"
        button.click()
        self.assertIn("이미 고장", devices.tell.call_args[0][0])
        del self.m.equipment["EQ-01"]
        button.click()
        self.assertIn("연결되어 있지", devices.tell.call_args[0][0])
        self.assertEqual(pipe.write.call_count, 1)

    def test_exit_asks_first(self):
        from unittest import mock
        self.window.show()
        with mock.patch.object(type(self.window.touch), "sure", return_value=False):
            self.click("관제 종료")
            self.assertTrue(self.window.isVisible())
        with mock.patch.object(type(self.window.touch), "sure", return_value=True):
            self.buttons["관제 종료"].click()
        self.assertFalse(self.window.isVisible())

    def test_camera_verdict_reaches_the_mock_equipment(self):
        import time
        from types import SimpleNamespace
        from unittest.mock import Mock
        from central.dashboard import Dashboard, Signals
        from central.mock_devices import MockDevices
        window = Dashboard(self.m, Signals())
        self.addCleanup(window.close)
        window.timer.stop()
        pipe = Mock()
        devices = MockDevices(window, dict(self.m.cfg), lambda *args: SimpleNamespace(stdin=pipe))
        feed = SimpleNamespace(latest=None)
        window.touch.factory.camera = SimpleNamespace(feed=feed)

        def see(age=0, **change):
            info = dict(sensor_valid=True, reason="OK", status="FAULT", pct=4.6)
            info.update(change)
            feed.latest = None, info, time.monotonic()-age
            devices.follow_camera()

        devices.follow_camera()
        see()
        pipe.write.assert_not_called()  # One verdict is not steady yet.
        devices.since -= 2
        see(age=3)
        see(sensor_valid=False, reason="BACKGROUND")
        pipe.write.assert_not_called()
        see()
        see()
        pipe.write.assert_called_once_with("camera FAULT 4.6\n")
        see(status="NORMAL", pct=.2)
        see()
        self.assertEqual(pipe.write.call_count, 1)  # A flicker is not a cleaning.
        see(status="NORMAL", pct=.2)
        devices.since -= 2
        see(status="NORMAL", pct=.2)
        self.assertEqual(pipe.write.call_args[0][0], "camera NORMAL 0.2\n")

    def test_mock_page(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from central.dashboard import Dashboard, QtWidgets, Signals
        from central.mock_devices import MockDevices
        window = Dashboard(self.m, Signals())
        self.addCleanup(window.close)
        window.timer.stop()
        pipe = Mock()
        devices = MockDevices(window, dict(self.m.cfg), lambda *args: SimpleNamespace(stdin=pipe))
        tiles = {b.text(): b for b in devices.page.findChildren(QtWidgets.QPushButton)}
        self.assertEqual(list(tiles), ["설비 1 고장", "설비 2 고장", "동시 고장", "작업 실패", "AGV 연결 끊김",
                                       "센서 복구 실패", "전체 정상으로", "AGV (모의)", "카메라 자동 출동",
                                       "화면 녹화 시작"])
        self.assertEqual(devices.hint(), "")  # Only on its own page.
        window.touch.tabs.setCurrentWidget(devices.page)
        self.assertIn("준비됨", devices.hint())
        for name, sent in (("동시 고장", "both"), ("작업 실패", "failed"), ("AGV 연결 끊김", "offline"),
                           ("센서 복구 실패", "unresolved"), ("전체 정상으로", "normal")):
            tiles[name].click()
            self.assertEqual(pipe.write.call_args[0][0], sent + "\n")
        self.click("E201")
        devices.mark()
        window.touch.tabs.setCurrentWidget(devices.page)  # A scenario shows the factory page.
        self.assertIn("작업 중", devices.hint())
        self.assertFalse(any(tiles[name].isEnabled() for name in ("동시 고장", "작업 실패", "전체 정상으로", "AGV (모의)")))
        self.assertTrue(tiles["화면 녹화 시작"].isEnabled())

    def test_log_colors(self):
        from central.touch import shade, BLUE, GREEN, RED
        for line, color in (("EQ-01 QUEUED", RED), ("EQ-01 COMPLETED 1", GREEN), ("EQ-01 FAILED 1", RED),
                            ("AGV offline", RED), ("MQTT disconnected", RED), ("MQTT connected", BLUE), ("ACK", BLUE)):
            self.assertEqual(shade(line), color, line)

    def test_agv_switch(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from central.dashboard import Dashboard, Signals
        from central.mock_devices import MockDevices
        window = Dashboard(self.m, Signals())
        self.addCleanup(window.close)
        window.timer.stop()
        pipe = Mock()
        devices = MockDevices(window, dict(self.m.cfg), lambda *args: SimpleNamespace(stdin=pipe))
        devices.confirm = Mock(return_value=False)
        devices.change_agv()
        pipe.write.assert_not_called()
        devices.confirm.return_value = True
        devices.change_agv()
        pipe.write.assert_called_once_with("agv real\n")
        self.assertTrue(devices.real_agv)
        self.click("E201")  # Never swap robots during a task.
        devices.change_agv()
        self.assertEqual((pipe.write.call_count, devices.real_agv), (1, True))

    def test_automatic_dispatch_switch(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from central.dashboard import Dashboard, Signals
        from central.mock_devices import MockDevices
        window = Dashboard(self.m, Signals())
        self.addCleanup(window.close)
        window.timer.stop()
        pipe = Mock()
        devices = MockDevices(window, dict(self.m.cfg), lambda *args: SimpleNamespace(stdin=pipe))
        devices.confirm = Mock(return_value=True)
        devices.mark()
        self.assertFalse(devices.follow.isEnabled())  # The mock AGV always follows the camera.
        devices.change_auto()
        pipe.write.assert_not_called()
        devices.change_agv()
        devices.mark()
        self.assertTrue(devices.follow.isEnabled())
        self.assertFalse(devices.auto)
        devices.confirm.return_value = False
        devices.follow.click()
        self.assertEqual((pipe.write.call_count, devices.auto), (1, False))
        devices.confirm.return_value = True
        devices.follow.click()
        self.assertEqual((pipe.write.call_args[0][0], devices.auto), ("auto on\n", True))
        self.assertIn("자동 출동", window.transport)
        self.click("E201")  # Off works at any moment, without a question.
        devices.confirm.reset_mock()
        devices.follow.click()
        self.assertEqual((pipe.write.call_args[0][0], devices.auto), ("auto off\n", False))
        devices.confirm.assert_not_called()
        self.step(20)
        devices.follow.click()
        devices.change_agv()  # Back to the mock AGV, then real again: off.
        devices.change_agv()
        self.assertEqual((devices.real_agv, devices.auto), (True, False))

    def test_detail_values(self):
        touch = self.window.touch
        self.step(4)
        self.assertEqual(self.m.stats("EQ-01")["faults"], 0)
        self.click("E201")
        self.window.refresh()
        data = self.m.equipment["EQ-01"]["sensor_data"]
        self.assertEqual((data["trip"], data["mock_motor_current"]), (1, 0))
        self.step(12)
        self.assertGreater(self.m.equipment["EQ-01"]["sensor_data"]["mock_motor_current"], 2)
        self.assertEqual((self.m.stats("EQ-01")["faults"], self.m.stats("EQ-02")["faults"]), (1, 0))
        normal, total = touch.uptime["EQ-01"]
        self.assertTrue(0 < normal < total)
        self.assertEqual(*touch.uptime["EQ-02"])
        # Real equipment sends no example values. The page must still draw.
        self.window.resize(800, 480)
        self.window.show()
        for target, values in (("EQ-01", {"trip": 0, "reset": 0, "safe": 1, "healthy": 1}), ("EQ-02", {})):
            self.m.equipment[target]["sensor_data"] = values
            touch.open(target)
            self.app.processEvents()
            self.window.grab()

    def test_alert_and_resume(self):
        touch = self.window.touch
        self.window.show()
        self.assertEqual(touch.alert.text(), "")
        self.assertFalse(touch.resume.isVisible())
        self.click("동시 고장")
        self.assertIn("EQ-01 E201 처리 중", touch.alert.text())
        self.assertIn("EQ-02 E202 대기", touch.alert.text())
        self.click("STOP")
        self.assertIn("운영자 정지", touch.alert.text())
        self.assertTrue(touch.resume.isVisible())
        self.assertFalse(touch.resume.isEnabled())
        self.step(2)
        self.assertTrue(touch.resume.isEnabled())
        touch.resume.click()
        self.window.refresh()
        self.assertEqual(self.m.control, "AUTO")
        self.assertFalse(touch.resume.isVisible())
        for key, steps, reason in (("ACK 누락", 6, "AGV 응답 없음"), ("작업 실패", 7, "모의 작업 실패"),
                                   ("복구 실패", 17, "센서가 복구되지 않음"), ("AGV 단절", 0, "")):
            self.click(key)
            self.step(steps)
            if reason:
                self.assertIn(reason, touch.alert.text())
        self.click("연결 끊기")
        self.assertIn("통신 끊김", touch.alert.text())
        self.assertFalse(touch.resume.isVisible())

    def test_silent_board_is_announced(self):
        touch = self.window.touch
        self.assertIsNone(touch.warning())
        self.m.cfg["external"] = ["EQ-01"]
        self.m.equipment.pop("EQ-01", None)
        self.assertIn("설비 1 신호 없음", touch.warning()[0])

    def test_layout_buttons_reach_the_mock_robot(self):
        import io
        from types import SimpleNamespace
        from central.dashboard import QtCore, QtGui
        from central.mock_devices import MockDevices
        pipe = SimpleNamespace(stdin=io.StringIO())
        MockDevices(self.window, dict(execution_mode="SIMULATION", host="127.0.0.1", port=1), lambda *a: pipe)
        view = self.window.touch.map
        view.resize(776, 362)
        view.grab()
        left = QtCore.Qt.LeftButton

        def tap(number):
            spot = view.buttons[number].center()
            view.mouseReleaseEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, spot, spot, left, left,
                                                     QtCore.Qt.NoModifier))
        self.window.model.moving = lambda: False
        for number in (0, 1):
            tap(number)
            self.assertEqual(self.window.model.scene, number)
            view.grab()
            self.window.touch.factory.grab()
        self.window.model.moving = lambda: True
        tap(0)
        self.assertEqual((self.window.model.scene, pipe.stdin.getvalue()), (1, "scene 1\n"))

    def test_factory_opens_only_live_equipment(self):
        from central import floor
        from central.dashboard import QtCore, QtGui
        touch = self.window.touch
        self.window.resize(800, 480)
        self.window.show()
        touch.tabs.setCurrentIndex(0)
        self.app.processEvents()
        plant = touch.tabs.currentWidget().layout().itemAt(0).widget()
        plant.grab()

        def tap(x, y):
            touch.tabs.setCurrentIndex(0)
            spot = QtCore.QPointF(x, y)
            left = QtCore.Qt.LeftButton
            plant.mouseReleaseEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, spot, spot, left, left,
                                                      QtCore.Qt.NoModifier))
            return touch.tabs.currentWidget()

        self.assertEqual(set(plant.spots), {"EQ-01", "EQ-02"})
        for target, areas in plant.spots.items():
            for area in areas:
                self.assertIs(tap(area.center().x(), area.center().y()), touch.details[target])
        self.assertEqual(touch.tabs.indexOf(tap(300, plant.height()-8)), 0)  # Bare floor.

    def test_pad_geometry(self):
        pad = self.window.touch.pad
        pad.resize(300, 300)
        spots = {(150, 40): "FORWARD", (150, 260): "BACKWARD", (40, 150): "LEFT", (260, 150): "RIGHT",
                 (150, 150): "STOP", (2, 2): None}
        for spot, name in spots.items():
            self.assertEqual(pad.hit(*spot), name)

    def test_arm_controls(self):
        touch = self.window.touch
        self.assertFalse(touch.jogs[0].isEnabled())
        self.click("수동")
        self.click("로봇팔")
        self.window.resize(800, 480)
        self.window.show()
        self.app.processEvents()
        self.assertLessEqual(self.window.minimumSizeHint().height(), 480)
        for name in ("ARM_LEFT", "ARM_RIGHT", "ARM_UP", "ARM_DOWN"):
            touch.arm_pad.press(name)
            touch.arm_pad.release()
            self.assertIn(name + " submitted", self.m.log[-2])
            self.assertIn("STOP submitted", self.m.log[-1])
            self.step()
        for button in touch.jogs:
            button.pressed.emit()
            self.assertIn(button.command + " submitted", self.m.log[-1])
            self.click("AGV 이동")  # Hiding the page while holding stops the arm.
            button.hideEvent(__import__("central.dashboard", fromlist=["QtGui"]).QtGui.QHideEvent())
            self.assertIn("STOP submitted", self.m.log[-1])
            self.click("로봇팔")
            self.step()
        for answer in (False, True):
            touch.sure = lambda *args: answer
            self.click("초기 자세로  (모두 0°)")
            self.assertEqual("ARM_HOME submitted" in self.m.log[-1], answer)

    def test_mock_tab_buttons(self):
        from central.dashboard import QtWidgets
        touch = self.window.touch
        for target in ("EQ-01", "EQ-02"):
            names = [b.text() for b in touch.details[target].findChildren(QtWidgets.QPushButton)]
            self.assertEqual(names, ["‹  공장 관제"])
        for number, target in (("1", "EQ-01"), ("2", "EQ-02")):
            self.click("초기화")
            self.click(f"설비 {number} 모의 고장 발생")
            self.assertEqual(self.m.active["equipment_id"], target)

    def test_recording(self):
        import tempfile
        import time
        from pathlib import Path
        from unittest import mock
        import central.recorder as recorder
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(recorder, "PART", 150_000):
            r = self.window.recorder
            r.folder = Path(tmp)
            self.click("화면 녹화 시작")
            self.assertIn("●", self.window.touch.header.text())
            end = time.monotonic()+3
            while time.monotonic() < end:
                self.app.processEvents()
                time.sleep(.005)
            self.window.refresh()
            self.assertIn("녹화 중지", r.buttons[0].text())
            r.buttons[0].click()
            self.assertFalse(r.active)
            self.assertNotIn("●&nbsp;", self.window.touch.header.text().split("SIMULATION")[1].split("</span>", 4)[-1])
            files = sorted(Path(tmp).glob("*.avi"))
            self.assertGreater(len(files), 1)
            for path in files:
                data = path.read_bytes()
                self.assertEqual((data[:4], int.from_bytes(data[4:8], "little")), (b"RIFF", len(data)-8))
            if importlib.util.find_spec("cv2"):
                import cv2
                frames = 0
                for path in files:
                    video = cv2.VideoCapture(str(path))
                    self.assertEqual(video.get(cv2.CAP_PROP_FPS), 10)
                    while video.read()[0]:
                        frames += 1
                    video.release()
                self.assertTrue(26 <= frames <= 31, frames)

    def test_read_only(self):
        from central.web.viewer import Viewer
        server = Viewer(self.m, "PC MOCK", 0)
        self.addCleanup(server.close)
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        self.addCleanup(conn.close)

        def request(path, code=200, method="GET"):
            conn.request(method, path)
            response = conn.getresponse()
            self.assertEqual(response.status, code)
            return response.read().decode()

        self.assertIn("PC MOCK", request("/"))
        self.click("E202")
        self.step(2)
        self.m.equipment["EQ-02"]["sensor_data"] = {"text": "<script>alert(1)</script>"}
        server.update(self.m)
        data = json.loads(request("/status.json"))
        self.assertEqual(data["stage"], "NAVIGATING")
        self.assertEqual(data["equipment"]["EQ-02"]["status"], "FAULT")
        self.assertNotIn("<script>", request("/"))
        request("/config.json", 404)
        request("/status.json", 501, "POST")
