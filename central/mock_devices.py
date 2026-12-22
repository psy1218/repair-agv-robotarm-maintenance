"""LCD buttons for the mock equipment and AGV that run beside the dashboard. SIMULATION only.

The dashboard never publishes a fault. It asks the separate mock process, which
publishes over MQTT the way the equipment does. Do not use with real devices.
"""
from pathlib import Path
import subprocess
import sys

from central.dashboard import QtWidgets as W
from central.recorder import Recorder
from common.constants import TASKS

SCENARIOS = (("전체 정상으로", "normal"), ("동시 고장", "both"), ("AGV 응답 없음", "noack"),
             ("작업 실패", "failed"), ("센서 복구 실패", "unresolved"), ("AGV 연결 끊김", "offline"))


def launch(port):
    return subprocess.Popen([sys.executable, "-B", "-m", "central.mock_peer", "--child", "--port", str(port)],
                            stdin=subprocess.PIPE, text=True, cwd=str(Path(__file__).parents[1]))


class MockDevices:
    def __init__(self, window, cfg, start=launch):
        if cfg["execution_mode"] != "SIMULATION" or cfg["host"] not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("Mock devices need SIMULATION and a local broker")
        self.window, self.m = window, window.model
        window.transport = "MQTT · 모의 장치"
        page = W.QWidget()
        grid = W.QGridLayout(page)
        for i, (label, name) in enumerate(SCENARIOS):
            button = W.QPushButton(label)
            button.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
            button.clicked.connect(lambda checked=False, n=name: self.scenario(n))
            grid.addWidget(button, *divmod(i, 2))
        row = grid.rowCount()
        for i, target in enumerate(TASKS):
            grid.addWidget(window.touch.trial(target, lambda t=target: self.fault(t)), row, i)
        grid.addWidget(Recorder(window).button(), row+1, 0, 1, 2)
        window.touch.tabs.addTab(page, "모의 시험")
        self.process = start(cfg["port"])

    def busy(self, target=None):
        tasks = self.m.queue + ([self.m.active] if self.m.active else [])
        return any(target in (None, task["equipment_id"]) for task in tasks)

    def fault(self, target):
        """The other equipment may be under repair: that is the queueing demonstration."""
        self.send("fault " + target, self.busy(target))

    def scenario(self, name):
        self.send(name, bool(self.m.active) if name == "normal" else self.busy())

    def send(self, line, blocked):
        if blocked:
            self.m.record("모의 시험 보류 · 진행 중이거나 대기 중인 작업 있음")
        else:
            try:
                self.process.stdin.write(line + "\n")
                self.process.stdin.flush()
                self.m.record("모의 시험 요청 · " + line)
            except OSError:
                self.m.record("모의 장치가 꺼져 있음")
        self.window.touch.tabs.setCurrentIndex(0)
        self.window.refresh()

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
