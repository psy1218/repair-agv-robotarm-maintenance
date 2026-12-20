try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets

from common.constants import TASKS
from common.mqtt import PREFIX


class Signals(QtCore.QObject):
    link = QtCore.Signal(bool)
    message = QtCore.Signal(str, bytes, bool)


class Dashboard(QtWidgets.QWidget):
    def __init__(self, model, signals):
        super().__init__()
        self.model = model
        self.moving = None
        self.setWindowTitle("RE:PAIR   /   SIMULATION")
        self.resize(800, 540)
        layout = QtWidgets.QVBoxLayout(self)
        self.summary = QtWidgets.QLabel()
        self.summary.setTextFormat(QtCore.Qt.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        for names in (("AUTO", "MANUAL", "STOP"), ("FORWARD", "BACKWARD", "LEFT", "RIGHT")):
            row = QtWidgets.QHBoxLayout()
            layout.addLayout(row)
            for name in names:
                button = QtWidgets.QPushButton(name)
                row.addWidget(button)
                if name == "STOP":
                    button.setStyleSheet("background:#ab2335;color:white;font-weight:bold;padding:10px")
                    button.pressed.connect(model.stop)
                elif name in ("AUTO", "MANUAL"):
                    button.clicked.connect(lambda checked=False, n=name: model.select(n))
                else:
                    button.pressed.connect(lambda n=name: self.press_move(n))
                    button.released.connect(lambda n=name: self.release_move(n))
        self.events = QtWidgets.QPlainTextEdit()
        self.events.setReadOnly(True)
        layout.addWidget(self.events)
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
            "MQTT {}    AGV {}    중앙 제어 {}".format(
                "연결" if m.connected else "끊김", m.boot or "실시간 연결 대기 (retain {})".format(availability),
                m.control),
            "AGV-01    {}    {}    {}    {}".format(
                a.get("mode", "-"), a.get("current_area", "-"), a.get("state", "-"),
                "LIVE" if m.agv and m.fresh(a) else "미확인"),
        ]
        for target in TASKS:
            frame = m.equipment.get(target) or m.retained.get("repair/equipment/" + target + "/status", {})
            lines.append("{}    {}    유효 {}    {}    수신 {}".format(
                target, frame.get("status", "-"), frame.get("sensor_valid", "-"),
                str(frame.get("sensor_data", {}))[:100], m.received.get(target, "실시간 수신 대기")))
        lines.append("작업    " + (m.active["equipment_id"] + " " + m.stage if m.active else "-"))
        lines.append("대기    " + " → ".join(t["equipment_id"] for t in m.queue))
        self.summary.setText("\n\n".join(lines))
        log = "\n".join(reversed(m.log))
        if self.events.toPlainText() != log:
            self.events.setPlainText(log)

    def closeEvent(self, event):
        self.timer.stop()
        if self.model.connected and (self.model.active or self.model.control == "MANUAL"):
            self.model.stop("shutdown")
        event.accept()
