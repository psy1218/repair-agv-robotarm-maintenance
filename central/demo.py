"""PC-only event source. No MQTT client, credentials, device drivers or persistent DB."""
import argparse
import json
from uuid import uuid4
from pathlib import Path

from central.dashboard import Dashboard, QtCore, QtWidgets, Signals, attach_web
from central.mock_readings import Readings
from central.recorder import Recorder
from central.scheduler import Central, stamp
from common.constants import TASKS
from common.mqtt import PREFIX
from simulator.equipment import Equipment


class Demo:
    stages = ("DISPATCHED", "NAVIGATING", "DOCKING", "WORK_READY", "REPAIRING", "VERIFYING")

    def __init__(self, database=":memory:"):
        cfg = json.loads(Path(__file__).with_name("config.example.json").read_text(encoding="utf8"))
        del cfg["real_task_sec"], cfg["real_verify_sec"]  # The simulated AGV is quick.
        self.model = Central(cfg, self.publish, database)
        self.sequence = 0
        self.readings = Readings()
        self.devices = {key: Equipment(key, "demo-" + uuid4().hex) for key in TASKS}
        self.reset()

    def reset(self):
        self.model.link(False)
        self.command = None
        self.index = 0
        self.issue = ""
        self.area = "HOME"
        self.faults = set()
        self.model.link(True)
        self.agv("availability", boot_id="pc", status="online")
        self.step()
        self.model.select("AUTO")
        self.model.record("PC MOCK · AUTO 대기")

    def send(self, topic, data, retained=False):
        self.model.receive(topic, json.dumps(data).encode(), retained)

    def agv(self, suffix, **fields):
        self.send(PREFIX + suffix, dict(agv_id="AGV-01", execution_mode="SIMULATION",
                                      timestamp=stamp(self.model.utc()), **fields))

    def sample(self, target, retained=False):
        fault = target in self.faults
        values = self.readings.sample(target, fault)
        frame, event = self.devices[target].sample("FAULT" if fault else "NORMAL",
                                                  self.issue != "invalid", stamp(self.model.utc()), values)
        self.send("repair/equipment/" + target + "/status", frame, retained)
        if event and not retained:
            self.send("repair/equipment/fault", event)

    def start(self, scenario):
        if scenario == "offline":
            self.issue = scenario
            self.agv("availability", boot_id="pc", status="offline")
            self.command = None
            return
        self.reset()
        self.issue = scenario
        if scenario == "disconnect":
            self.model.link(False)
            return
        if scenario == "stale":
            return
        if scenario == "retain":
            self.model.equipment.clear()
            self.model.received.clear()
            self.faults.add("EQ-02")
            self.sample("EQ-02", True)
            return
        targets = ("EQ-02", "EQ-01") if scenario == "both" else (
            "EQ-01" if scenario == "reset" else "EQ-02",)
        for target in targets:
            self.faults.add(target)
            self.sample(target)
        self.model.tick()

    def publish(self, topic, payload, qos, retain):
        data = json.loads(payload)
        action = data["cmd_string"]
        if action in ("RESET", "CLEAN"):
            self.command, self.index = data, 0
        elif action in ("STOP", "VERIFY"):
            self.command = None
        return True

    def step(self):
        m = self.model
        if not m.connected:
            return
        previous = self.command
        if self.issue not in ("stale", "retain"):
            for key in TASKS:
                self.sample(key)
        if self.issue == "offline":
            return
        if previous and not self.command:
            # Show the VERIFY -> IDLE interval before the next heartbeat.
            return
        self.sequence += 1
        cmd = self.command
        status = dict(boot_id="pc", sequence=self.sequence, current_area=self.area,
                      mode="AUTO", state="IDLE", task_id=None)
        if cmd:
            target = cmd["equipment_id"]
            if self.index >= 2:
                self.area = target
            status.update(task_id=cmd["task_id"], current_area=self.area,
                          state=self.stages[min(self.index, len(self.stages) - 1)])
            if self.index == 0 and self.issue != "noack":
                status["ack"] = dict(task_id=cmd["task_id"], accepted=True, reason=None)
        self.agv("status", **status)
        if not cmd or self.command is not cmd or self.issue == "noack":
            return
        if self.index == len(self.stages) - 1:
            failed = self.issue == "failed"
            self.agv("result", task_id=cmd["task_id"], equipment_id=target,
                     error_code=cmd["error_code"], result="FAILED" if failed else "SUCCESS",
                     message="Mock task failed" if failed else "Mock motion")
            if failed:
                self.command = None
                return
            if self.issue != "unresolved":
                self.faults.discard(target)
        self.index += 1


class DemoWindow(Dashboard):
    def __init__(self, demo):
        signals = Signals()
        super().__init__(demo.model, signals)
        self.signals = signals
        self.transport = "MOCK"
        self.refresh()
        self.setWindowTitle("RE:PAIR   /   MOCK   /   SIMULATION")
        controls = QtWidgets.QGridLayout()
        page = QtWidgets.QWidget()
        page.setLayout(controls)
        self.touch.tabs.addTab(page, "모의 시험")
        actions = [("초기화", ""), ("E201", "reset"), ("E202", "clean"), ("동시 고장", "both"),
                   ("ACK 누락", "noack"), ("복구 실패", "unresolved"), ("센서 무효", "invalid"),
                   ("상태 만료", "stale"), ("RETAIN", "retain"), ("연결 끊기", "disconnect"),
                   ("작업 실패", "failed"), ("AGV 단절", "offline")]
        for i, (name, key) in enumerate(actions):
            button = QtWidgets.QPushButton(name)
            button.clicked.connect(lambda checked=False, k=key: self.scenario(demo, k))
            controls.addWidget(button, i // 4, i % 4)
        row = controls.rowCount()
        controls.addWidget(self.touch.trial("EQ-01", lambda: self.scenario(demo, "reset")), row, 0, 1, 2)
        controls.addWidget(self.touch.trial("EQ-02", lambda: self.scenario(demo, "clean")), row, 2, 1, 2)
        controls.addWidget(Recorder(self).button(), row+1, 0, 1, 4)
        self.pulse = QtCore.QTimer(self)
        self.pulse.timeout.connect(demo.step)
        self.pulse.start(1200)
        self.resize(920, 680)

    def scenario(self, demo, key):
        demo.start(key) if key else demo.reset()
        self.touch.tabs.setCurrentIndex(0)
        self.refresh()


def main():
    from central.vision import panel
    parser = argparse.ArgumentParser()
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--save-demo", action="store_true", help="keep a separate simulation history")
    parser.add_argument("--capture", type=Path, help="save this Qt window only, after startup")
    panel.options(parser)
    parser.add_argument("--web", type=int, default=8765, help="local viewer port, 0 disables")
    args = parser.parse_args()
    app = QtWidgets.QApplication([])
    demo = Demo(str(Path(__file__).with_name("demo.sqlite")) if args.save_demo else ":memory:")
    window = DemoWindow(demo)
    panel.attach(window, args)
    viewer = attach_web(window, "MOCK", args.web)
    window.showFullScreen() if args.fullscreen else window.show()
    if args.capture:
        QtCore.QTimer.singleShot(1800, lambda: window.grab().save(str(args.capture)))
    try:
        return (app.exec if hasattr(app, "exec") else app.exec_)()
    finally:
        if viewer:
            viewer.close()
        demo.model.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
