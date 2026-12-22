import sys
try:
    from PySide2 import QtCore, QtWidgets, QtGui
except ImportError:
    from PySide6 import QtCore, QtWidgets, QtGui

from common.constants import TASKS
from common.mqtt import PREFIX


def attach_web(window, source, port):
    if not port:
        return None
    from central.web.viewer import Viewer
    try:
        viewer = Viewer(window.model, source, port)
    except (OSError, OverflowError) as exc:
        window.model.record("웹 조회 시작 실패 " + str(exc))
        return None
    window.timer.timeout.connect(lambda: viewer.update(window.model))
    window.model.record(f"읽기 전용 http://127.0.0.1:{viewer.server_port}/")
    return viewer


class Signals(QtCore.QObject):
    link = QtCore.Signal(bool)
    message = QtCore.Signal(str, bytes, bool)


class Dashboard(QtWidgets.QWidget):
    def __init__(self, model, signals):
        super().__init__()
        from central.touch import Touch
        if sys.platform == "win32":
            QtGui.QFontDatabase.addApplicationFont("C:/Windows/Fonts/malgun.ttf")
            self.setFont(QtGui.QFont("Malgun Gothic"))
        else:
            self.setFont(QtGui.QFont("Noto Sans CJK KR"))
        self.model = model
        self.moving = None
        self.transport = "MQTT"
        self.setWindowTitle("RE:PAIR   /   SIMULATION")
        self.resize(800, 540)
        layout = QtWidgets.QVBoxLayout(self)
        self.summary = QtWidgets.QLabel()
        self.summary.setTextFormat(QtCore.Qt.PlainText)
        self.summary.setWordWrap(True)
        self.touch = Touch(self, layout)
        signals.link.connect(self.link)
        signals.message.connect(self.message)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)
        self.refresh()

    def press_move(self, direction):
        if self.moving is None and self.model.move(direction):
            self.moving = direction

    def release_move(self, direction):
        if self.moving == direction:
            self.moving = None
            if self.model.control == "MANUAL":
                self.model.stop()

    @QtCore.Slot(bool)
    def link(self, connected):
        self.model.link(connected)

    @QtCore.Slot(str, bytes, bool)
    def message(self, topic, payload, retained):
        self.model.receive(topic, payload, retained)

    def refresh(self):
        m = self.model
        m.tick()
        a = m.agv or m.retained.get(PREFIX + "status", {})
        availability = m.retained.get(PREFIX + "availability", {}).get("status", "-")
        lines = [
            "{} {}    AGV {}    중앙 제어 {}".format(self.transport,
                "연결" if m.connected else "끊김", m.boot or "실시간 연결 대기 (retain {})".format(availability),
                m.control),
            "AGV-01    {}    {}    {}    {}".format(
                a.get("mode", "-"), a.get("current_area", "-"), a.get("state", "-"),
                "LIVE" if m.agv and m.fresh(a) else "미확인"),
        ]
        for target in TASKS:
            frame = m.equipment.get(target) or m.retained.get("repair/equipment/" + target + "/status", {})
            lines.append("{}    {}    {}    유효 {}    {}    수신 {}".format(
                target, m.sensor_source(target), frame.get("status", "-"), frame.get("sensor_valid", "-"),
                str(frame.get("sensor_data", {}))[:100], m.received.get(target, "실시간 수신 대기")))
        task = "VERIFY 발행 · AGV IDLE 대기" if m.wait_idle_until is not None else "-"
        if m.active:
            task = "{} {} {} {}".format(m.active["equipment_id"], m.active["task_id"][:8],
                                        m.stage, "ACK 확인" if m.acked else "ACK 대기")
        lines.append("작업    " + task)
        lines.append("대기    " + " → ".join(t["equipment_id"] for t in m.queue))
        self.summary.setText("\n\n".join(lines))
        self.touch.update(self.transport)
        from central.touch import korean
        log = "\n".join(line[:9] + korean(line[9:]) for line in reversed(m.log))
        if self.events.toPlainText() != log:
            self.events.setPlainText(log)

    def closeEvent(self, event):
        self.timer.stop()
        if getattr(self, "recorder", None):
            self.recorder.stop()
        if self.model.connected and (self.model.active or self.model.control == "MANUAL"):
            self.model.stop("shutdown")
        event.accept()
