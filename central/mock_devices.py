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
from central.touch import BLUE, GOLD, RED, Qt, Tile
from common.constants import TASKS

# "noack" stays available in the mock process, but looks like "offline" on the screen.
FAILURES = (("작업 실패", "일시 정지", "failed"), ("AGV 연결 끊김", "작업 중단", "offline"),
            ("센서 복구 실패", "완료로 인정 안 함", "unresolved"))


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
        self.page = W.QWidget()
        grid = W.QGridLayout(self.page)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setSpacing(6)
        self.faults = {}
        for target in TASKS:
            tile = self.faults[target] = Tile(f"설비 {target[-1]} 고장", "실물 보드" if target in external else "모의 신호")
            tile.clicked.connect(lambda checked=False, t=target: self.fault(t))
        self.scenes = [self.tile("동시 고장", "설비 1부터 처리", "both")] + [self.tile(*each) for each in FAILURES]
        self.clear = self.tile("전체 정상으로", "다시 시작 전에 누르기", "normal")
        self.real_agv = False
        self.switch = Tile("", "")
        self.switch.clicked.connect(lambda checked=False: self.change_agv())
        self.auto = False
        self.follow = Tile("카메라 자동 출동", "")
        self.follow.clicked.connect(lambda checked=False: self.change_auto())
        record = Recorder(window).button(Tile("", "영상으로 저장"))
        record.setObjectName("tile")
        for row, (name, color, tiles) in enumerate((("고장", GOLD, [*self.faults.values(), self.scenes[0]]),
                                                    ("예외", RED, self.scenes[1:]),
                                                    ("관리", BLUE, [self.clear, self.switch, self.follow, record]))):
            title = W.QLabel(name)
            title.setAlignment(Qt.AlignCenter)
            title.setFixedWidth(54)
            title.setStyleSheet(f"background:#0f1c30;border-left:5px solid {color};color:{color};font-size:17px;font-weight:bold")
            grid.addWidget(title, row, 0)
            wide = 12//len(tiles)  # Rows of three and of four share the same edges.
            for i, tile in enumerate(tiles):
                grid.addWidget(tile, row, 1+i*wide, 1, wide)
            grid.setRowStretch(row, 1)
        for column in range(1, 13):
            grid.setColumnStretch(column, 1)
        window.touch.tabs.addTab(self.page, "모의 시험")
        window.touch.hint = self.hint
        self.name_switch()
        self.process = start(cfg["port"], external) if external else start(cfg["port"])
        self.verdict, self.since, self.told = None, 0, None
        window.timer.timeout.connect(self.follow_camera)
        window.timer.timeout.connect(self.mark)
        window.touch.map.changed.connect(self.layout)

    def tile(self, name, note, scenario):
        tile = Tile(name, note)
        tile.clicked.connect(lambda checked=False: self.scenario(scenario))
        return tile

    def hint(self):
        if self.window.touch.tabs.currentWidget() is not self.page:
            return ""
        return "작업 중  ·  끝난 뒤에 눌러 주세요" if self.busy() else "준비됨  ·  시나리오를 눌러 시작하세요"

    def mark(self):
        """The same rules as in send(), shown before the touch."""
        wait = "작업이 끝난 뒤"
        for target, tile in self.faults.items():
            tile.block(wait if self.busy(target) else "")
        for tile in self.scenes + [self.switch]:
            tile.block(wait if self.busy() else "")
        self.clear.block(wait if self.m.active else "")
        self.follow.block("" if self.real_agv else "모의는 늘 자동")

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
        self.switch.setText("AGV (실물)" if self.real_agv else "AGV (모의)")
        self.switch.note = "누르면 모의로" if self.real_agv else "누르면 실물로"
        self.follow.note = "켜짐 · 누르면 끄기" if self.auto else "꺼짐 · 누르면 켜기"
        self.follow.setStyleSheet("background:#4a3a10;border-color:#ffce66" if self.auto else "")
        self.follow.update()
        real = ["설비 " + target[-1] for target in TASKS
                if target in self.external or target == "EQ-02" and self.window.touch.factory.camera]
        parts = ["설비 실물" if len(real) == len(TASKS) else real[0] + " 실물"] if real else ["설비 모의"]
        self.window.transport = " · ".join(parts + ["AGV (실물)" if self.real_agv else "AGV (모의)"] + ["자동 출동"]*self.auto)

    def change_agv(self):
        """The real AGV moves on the next fault, so ask first. Always starts with the mock one."""
        if not self.real_agv and not self.busy() and not self.confirm(
                "실물 AGV로 바꿀까요?\n\n고장이 생기면 AGV가 실제로 움직입니다.\n(카메라 자동 출동은 꺼진 채로 시작합니다)\n"
                "주변을 비우고 전원 차단 수단을 확인하세요.", "실물로 바꾸기"):
            return
        if self.send("agv mock" if self.real_agv else "agv real", self.busy()):
            self.real_agv, self.auto = not self.real_agv, False
            self.name_switch()
            self.window.refresh()

    def change_auto(self):
        """Off at every start and after every AGV change. Switching off never needs a question."""
        if not self.real_agv or not self.auto and not self.confirm(
                "카메라 자동 출동을 켤까요?\n\n카메라가 오염을 찾으면 버튼 없이\n실물 AGV가 바로 출발합니다.\n"
                "지금 이미 오염이면 켜자마자 출발합니다.\n주변을 비우고 전원 차단 수단을 확인하세요.", "자동 출동 켜기"):
            return
        if self.send("auto off" if self.auto else "auto on", False):
            self.auto = not self.auto
            self.name_switch()
            self.window.refresh()

    def confirm(self, text, accept):
        box = W.QMessageBox(self.window)
        box.setText(text)
        yes = box.addButton(accept, W.QMessageBox.AcceptRole)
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
