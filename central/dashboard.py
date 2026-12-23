import sys
try:
    from PySide2 import QtCore, QtWidgets, QtGui
except ImportError:
    from PySide6 import QtCore, QtWidgets, QtGui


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
        self.touch.update(self.transport)

    def closeEvent(self, event):
        self.timer.stop()
        if getattr(self, "recorder", None):
            self.recorder.stop()
        if self.model.connected and (self.model.active or self.model.control == "MANUAL"):
            self.model.stop("shutdown")
        event.accept()
