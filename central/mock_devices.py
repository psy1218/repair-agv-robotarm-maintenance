"""LCD buttons for the mock equipment and AGV that run beside the dashboard. SIMULATION only.

The dashboard never publishes a fault. It asks the separate mock process, which
publishes over MQTT the way the equipment does. Do not use with real devices.
"""
from pathlib import Path
import subprocess
import sys
import time

from central.dashboard import QtWidgets as W
from central.recorder import Recorder
from common.constants import TASKS

SCENARIOS = (("전체 정상으로", "normal"), ("동시 고장", "both"), ("AGV 응답 없음", "noack"),
             ("작업 실패", "failed"), ("센서 복구 실패", "unresolved"), ("AGV 연결 끊김", "offline"))


def launch(port, external=()):
    return subprocess.Popen([sys.executable, "-B", "-m", "central.mock_peer", "--child", "--port", str(port),
                             "--external", *external],
                            stdin=subprocess.PIPE, text=True, cwd=str(Path(__file__).parents[1]))


class MockDevices:
    STEADY = 1.5  # Seconds one camera verdict must last before the AGV hears about it.

    def __init__(self, window, cfg, start=launch):
        if cfg["execution_mode"] != "SIMULATION" or cfg["host"] not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("Mock devices need SIMULATION and a local broker")
        self.window, self.m = window, window.model
        external = self.external = cfg.get("external", [])
        page = W.QWidget()
        grid = W.QGridLayout(page)
        for i, (label, name) in enumerate(SCENARIOS):
            button = W.QPushButton(label)
            button.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
            button.clicked.connect(lambda checked=False, n=name: self.scenario(n))
            grid.addWidget(button, *divmod(i, 2))
        row = grid.rowCount()
        for i, target in enumerate(TASKS):
            button = window.touch.trial(target, lambda t=target: self.fault(t))
            if target in external:
                button.setText(f"설비 {target[-1]} 고장 발생 (실물 보드)")
            grid.addWidget(button, row, i)
        self.real_agv = False
        self.switch = W.QPushButton()
        self.switch.setObjectName("trial")
        self.switch.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.switch.clicked.connect(lambda checked=False: self.change_agv())
        self.name_switch()
        grid.addWidget(self.switch, row+1, 0)
        grid.addWidget(Recorder(window).button(), row+1, 1)
        window.touch.tabs.addTab(page, "모의 시험")
        self.process = start(cfg["port"], external) if external else start(cfg["port"])
        self.verdict, self.since, self.told = None, 0, None
        window.timer.timeout.connect(self.follow_camera)
        window.touch.map.changed.connect(self.layout)

    def layout(self, number):
        try:
            self.process.stdin.write(f"scene {number}\n")
            self.process.stdin.flush()
        except OSError:
            self.m.record("모의 장치가 꺼져 있음")

    def follow_camera(self):
        """Hand a confirmed camera verdict to the mock equipment, which reports it over MQTT."""
        camera = self.window.touch.factory.camera
        latest, now = camera and camera.feed.latest, time.monotonic()
        if not latest or now-latest[2] > 1:
            return
        info = latest[1]
        if not info.get("sensor_valid") or info.get("reason") != "OK" or info.get("pct") is None:
            return  # A covered window or a lost picture changes nothing.
        if info["status"] != self.verdict:
            self.verdict, self.since = info["status"], now
        if self.verdict == self.told or now-self.since < self.STEADY:
            return
        try:
            self.process.stdin.write(f'camera {self.verdict} {info["pct"]:.1f}\n')
            self.process.stdin.flush()
        except OSError:
            return
        if self.verdict == "FAULT" or self.told:
            self.m.record("카메라 확정 · EQ-02 " + ("오염 {:.1f}%" if self.verdict == "FAULT" else "깨끗함 {:.1f}%").format(info["pct"]))
        self.told = self.verdict

    def name_switch(self):
        self.switch.setText("AGV: 실물  (누르면 모의)" if self.real_agv else "AGV: 모의  (누르면 실물)")
        real = ["설비 " + target[-1] for target in TASKS
                if target in self.external or target == "EQ-02" and self.window.touch.factory.camera]
        parts = ["설비 실물" if len(real) == len(TASKS) else real[0] + " 실물"] if real else ["설비 모의"]
        self.window.transport = " · ".join(parts + ["AGV 실물" if self.real_agv else "AGV 모의"])

    def change_agv(self):
        """The real AGV moves on the next fault, so ask first. Always starts with the mock one."""
        if not self.real_agv and not self.busy() and not self.confirm():
            return
        if self.send("agv mock" if self.real_agv else "agv real", self.busy()):
            self.real_agv = not self.real_agv
            self.name_switch()
            self.window.refresh()

    def confirm(self):
        box = W.QMessageBox(self.window)
        box.setText("실물 AGV로 바꿀까요?\n\n고장이 생기면 AGV가 실제로 움직입니다.\n(카메라가 찾은 오염만으로는 움직이지 않습니다)\n주변을 비우고 전원 차단 수단을 확인하세요.")
        yes = box.addButton("실물로 바꾸기", W.QMessageBox.AcceptRole)
        no = box.addButton("취소", W.QMessageBox.RejectRole)
        box.setDefaultButton(no)
        (box.exec if hasattr(box, "exec") else box.exec_)()
        return box.clickedButton() is yes

    def tell(self, text):
        box = W.QMessageBox(self.window)
        box.setText(text)
        box.addButton("확인", W.QMessageBox.AcceptRole)
        (box.exec if hasattr(box, "exec") else box.exec_)()

    def busy(self, target=None):
        tasks = self.m.queue + ([self.m.active] if self.m.active else [])
        return any(target in (None, task["equipment_id"]) for task in tasks)

    def fault(self, target):
        """The other equipment may be under repair: that is the queueing demonstration."""
        if target in self.external:
            name = f"설비 {target[-1]}"
            if self.m.sensor_source(target) != "LIVE":
                self.tell(name + " 보드가 연결되어 있지 않습니다.\n\n보드 전원과 Wi-Fi를 확인하세요.")
                return
            if self.m.equipment[target]["status"] == "FAULT" and not self.busy(target):
                self.tell(name + "은 이미 고장 상태입니다.\n\n리셋 버튼을 눌러 초록불로 바꾼 뒤 다시 누르세요.")
                return
        self.send("fault " + target, self.busy(target))

    def scenario(self, name):
        self.send(name, bool(self.m.active) if name == "normal" else self.busy())

    def send(self, line, blocked):
        sent = False
        if blocked:
            self.m.record("모의 시험 보류 · 진행 중이거나 대기 중인 작업 있음")
        else:
            try:
                self.process.stdin.write(line + "\n")
                self.process.stdin.flush()
                sent = True
                self.m.record("모의 시험 요청 · " + line)
            except OSError:
                self.m.record("모의 장치가 꺼져 있음")
        self.window.touch.tabs.setCurrentIndex(0)
        self.window.refresh()
        return sent

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
