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
        from central.touch import NAMES, WORDS, korean, local, readings
        a = m.agv or m.retained.get(PREFIX + "status", {})
        live = bool(m.agv and m.fresh(a))
        gap = "  ·  "
        lines = [
            "통신    " + gap.join(["연결" if m.connected else "끊김",
                                  "관제 모드 " + {"AUTO": "자동", "MANUAL": "수동", "HOLD": "일시 정지"}[m.control]]),
            "AGV-01    " + gap.join(["실시간" if live else "미확인", WORDS.get(a.get("state"), "—"),
                                     "위치 " + (a.get("current_area") or "—"),
                                     "접속 번호 " + m.boot if m.boot else "실시간 연결 대기"]),
        ]
        sources = dict(LIVE="실시간", STALE="신호 끊김", RETAIN="저장된 값", UNKNOWN="미수신")
        for target in TASKS:
            frame = m.equipment.get(target) or m.retained.get("repair/equipment/" + target + "/status", {})
            valid = {True: "센서 유효", False: "센서 무효"}.get(frame.get("sensor_valid"), "센서 미확인")
            text = f"{target} {NAMES[target]}    " + gap.join(
                [sources[m.sensor_source(target)], WORDS.get(frame.get("status"), "—"), valid])
            values = readings(target, frame.get("sensor_data", {}))
            if values:
                text += "\n" + gap.join(values)
            text += "\n마지막 수신 " + local(m.received.get(target))
            if target == "EQ-02" and self.touch.factory.camera:
                text += gap + "실제 카메라 판정은 설비 2 탭"
            lines.append(text)
        task = "없음"
        if m.wait_idle_until is not None:
            task = "검증 완료" + gap + "AGV 대기 복귀 확인 중"
        if m.active:
            task = gap.join([m.active["equipment_id"], WORDS.get(m.stage, m.stage), "AGV 수락" if m.acked else "AGV 응답 대기",
                             "번호 " + m.active["task_id"][:8]])
        lines.append("진행 중 작업    " + task + "\n대기 작업    " + (" → ".join(t["equipment_id"] for t in m.queue) or "없음"))
        self.summary.setText("\n\n".join(lines))
        self.touch.update(self.transport)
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
