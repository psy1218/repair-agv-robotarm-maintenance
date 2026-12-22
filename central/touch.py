"""LCD presentation. The scheduler is the sole owner of control and task transitions."""
from datetime import datetime, timezone
from html import escape
from common.constants import TASKS
from central.dashboard import QtCore, QtGui, QtWidgets as W

GREEN, RED, GOLD, BLUE, GRAY = "#49e1ae", "#ff737f", "#ffce66", "#65b5ff", "#9aacc4"
PHASES = ("대기", "배정", "이동", "도킹", "작업", "검증", "완료")
STEPS = dict(DISPATCHED=1, NAVIGATING=2, DOCKING=3, WORK_READY=3, REPAIRING=4,
             VERIFYING=5, COMPLETED=6)
COLORS = {"빨강": "#ec545f", "파랑": "#458cff", "보라": "#ab77f5",
          "초록": "#47ba87", "주황": "#ff9145", "노랑": "#f7ce52"}
STYLE = """
QWidget {background:#0a1322;color:#eef5ff;font-size:15px;}
QLabel {background:transparent;}
QLabel#box,QPlainTextEdit,QTextBrowser {background:#152338;border:1px solid #293d57;
 border-radius:9px;padding:7px;}
QTabWidget::pane {border:0;}
QTabBar::tab, QPushButton {background:#1c304b;font-weight:bold;border:1px solid #2c4361;
 border-radius:7px;padding:0 12px;margin-right:3px;min-height:44px;}
QTabBar::tab:selected,QPushButton:pressed {background:#145ed4;border-color:#519aff;}
QPushButton#stop {background:#c32942;border:1px solid #ff7281;font-size:19px;min-width:94px;}
QPushButton#stop:pressed {background:#90132b;}
QScrollBar:vertical {width:22px;}
"""


def label(box=False):
    widget = W.QLabel()
    widget.setTextFormat(QtCore.Qt.RichText)
    widget.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
    if box:
        widget.setObjectName("box")
    return widget


def ink(text, color, size=15):
    return f'<span style="color:{color};font-size:{size}px;font-weight:600">{escape(str(text))}</span>'


def local(value):
    """UTC wire time to the same local clock as the header."""
    if not value:
        return "—"
    utc = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return utc.astimezone().strftime("%m-%d %H:%M:%S")


def page(tabs, name):
    widget = W.QWidget()
    tabs.addTab(widget, name)
    layout = W.QVBoxLayout(widget)
    layout.setContentsMargins(0, 6, 0, 0)
    layout.setSpacing(6)
    return layout


class Map(W.QWidget):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        side = min(self.height()-24, self.width()//2-20)
        if side < 1:
            p.end()
            return
        p.save()
        p.translate(10, 12)
        p.scale(side/986, side/986)
        p.fillRect(0, 0, 986, 986, QtGui.QColor("#dae3eb"))
        p.setPen(QtGui.QPen(QtGui.QColor("#101820"), 20))
        p.drawRect(150, 150, 686, 686)
        mapping = self.model.cfg.get("zones", {})
        for color, data in mapping.items():
            if color in COLORS and data.get("center_mm"):
                x, y = data["center_mm"]
                p.fillRect(x-75, y-75, 150, 150, QtGui.QColor(COLORS[color]))
        p.restore()
        left = side + 35
        p.setPen(QtGui.QColor("#ffffff"))
        p.drawText(left, 32, "986 × 986 mm   /   주행선 20 mm")
        for i, (color, hexcode) in enumerate(COLORS.items()):
            data = mapping.get(color, {})
            y = 52 + 31*i
            p.fillRect(left, y, 19, 19, QtGui.QColor(hexcode))
            p.drawText(left+32, y+16, color + "   " + (data.get("area") or "미지정"))
        p.drawText(left, 267, "색상 150 mm  ·  빨강 ↔ 파랑 355 mm")
        p.drawText(left, 299, "개략도   /   실시간 좌표 없음")
        p.end()


class Touch:
    def __init__(self, window, layout):
        self.m = window.model
        window.setStyleSheet(STYLE)
        layout.setContentsMargins(12, 7, 12, 8)
        layout.setSpacing(5)
        top = W.QHBoxLayout()
        layout.addLayout(top)
        self.header = label()
        top.addWidget(self.header, 1)
        stop = W.QPushButton("STOP")
        stop.setObjectName("stop")
        stop.pressed.connect(self.m.stop)
        top.addWidget(stop)
        tabs = self.tabs = W.QTabWidget()
        layout.addWidget(tabs, 1)
        main = page(tabs, "종합 관제")
        row = W.QHBoxLayout()
        main.addLayout(row)
        self.cards = {}
        for target in TASKS:
            card = label(True)
            card.setMinimumHeight(86)
            row.addWidget(card)
            self.cards[target] = card
        self.agv = label(True)
        self.agv.setMinimumHeight(64)
        main.addWidget(self.agv)
        bar = W.QHBoxLayout()
        main.addLayout(bar)
        self.steps = []
        for name in PHASES:
            item = label()
            item.setText(name)
            item.setAlignment(QtCore.Qt.AlignCenter)
            item.setMinimumHeight(34)
            bar.addWidget(item)
            self.steps.append(item)
        self.note = label()
        main.addWidget(self.note)
        window.events = W.QPlainTextEdit()
        window.events.setReadOnly(True)
        window.events.setMinimumHeight(45)
        main.addWidget(window.events, 1)

        control = page(tabs, "수동 제어")
        self.control = label(True)
        control.addWidget(self.control)
        grid = W.QGridLayout()
        control.addLayout(grid, 1)
        for i, name in enumerate(("AUTO", "FORWARD", "MANUAL", "LEFT", "BACKWARD", "RIGHT")):
            b = W.QPushButton(name)
            b.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
            if name in ("AUTO", "MANUAL"):
                b.clicked.connect(lambda checked=False, n=name: self.m.select(n))
            else:
                b.pressed.connect(lambda n=name: window.press_move(n))
                b.released.connect(lambda n=name: window.release_move(n))
            grid.addWidget(b, *divmod(i, 3))
        control.addWidget(W.QLabel("실시간 IDLE 확인 후 모드 선택    ·    방향 버튼을 놓으면 STOP 요청"))
        self.history = W.QTextBrowser()
        self.history.setOpenLinks(False)
        W.QScroller.grabGesture(self.history.viewport(), W.QScroller.TouchGesture)
        page(tabs, "작업 이력").addWidget(self.history)
        self.version = None
        page(tabs, "구역도").addWidget(Map(self.m))
        detail = page(tabs, "상세 신호")
        detail.addWidget(window.summary)
        close = W.QPushButton("관제 종료")
        close.clicked.connect(window.close)
        detail.addWidget(close)

    def update(self, transport):
        m = self.m
        self.header.setText(" &nbsp; ".join([
            ink("RE:PAIR", "#ffffff", 22), ink("SIMULATION", GOLD, 13),
            ink(transport + (" 연결" if m.connected else " 끊김"), GREEN if m.connected else GRAY),
            ink(m.control, GOLD if m.control == "HOLD" else BLUE),
            datetime.now().strftime("%H:%M:%S")]))
        for target, widget in self.cards.items():
            f = m.equipment.get(target) or m.retained.get(f"repair/equipment/{target}/status", {})
            source = m.sensor_source(target)
            live = source == "LIVE"
            valid = f.get("sensor_valid")
            fault = f.get("status") == "FAULT"
            color = GRAY if not live else GOLD if not valid else RED if fault else GREEN
            value = f.get("sensor_data", {}).get(m.cfg.get("contamination_key", "contamination"))
            pct = f"{value:.1f}%" if type(value) in (float, int) and 0 <= value <= 100 else "—"
            state = f.get("status", "미수신")
            received = local(m.received.get(target))[-8:]
            sensor = "미확인" if not live else "유효" if valid else "무효"
            detail = "오염도 " + pct if target == "EQ-02" else "보호 정지"
            widget.setText(f'{ink(target, "#ffffff", 18)} &nbsp; {TASKS[target][1]} &nbsp; '
                           f'{ink("● " + source, GREEN if live else GRAY, 13)}<br>'
                           f'{ink(state, color, 21)} &nbsp; {f.get("error_code","")} &nbsp; {detail}<br>'
                           f'{ink("센서 " + sensor + "    /    수신 " + received, GRAY, 13)}')
        a = m.agv or {}
        active = m.active
        live = bool(a and m.fresh(a))
        target = active["equipment_id"] if active else "—"
        job = TASKS[target][1] if active else "—"
        stage = m.stage if active else a.get("state", "—")
        ack = ("ACK 확인" if m.acked else "ACK 대기") if active else ""
        self.agv.setText(f'{ink("AGV-01", "#ffffff", 17)} &nbsp; '
                         f'{ink("● LIVE" if live else "● 미확인", GREEN if live else GRAY)} &nbsp; '
                         f'{ink(stage, BLUE if live else GRAY, 17)} &nbsp; {job} &nbsp; {ack}<br>'
                         f'현재 {a.get("current_area") or "—"} &nbsp; → &nbsp; 목적지 {target}'
                         f' &nbsp; | &nbsp; AGV {a.get("mode", "—")} &nbsp; '
                         f'{ink("작업 " + active["task_id"][:8] if active else "", GRAY, 14)}')
        rows = m.history()
        last = rows[0] if rows else {}
        index = STEPS.get(stage, 0) if active else int(last.get("state") == "COMPLETED" and not m.queue)*6
        for i, item in enumerate(self.steps):
            bg = ("#1566cf" if index != 6 else "#087758") if i == index else "#192d46"
            item.setStyleSheet(f"background:{bg};border-radius:6px;font-weight:bold")
        queue = "  →  ".join(t["equipment_id"] for t in m.queue) or "없음"
        note = "VERIFY 발행 · IDLE 대기" if m.wait_idle_until else (
            "HOLD · IDLE 확인 후 모드 선택" if m.control == "HOLD" else
            f"제한 시간 {max(0, int(m.deadline-m.clock()))}초" if active else last.get("state", "대기"))
        self.note.setText(ink("대기열   " + queue, GOLD) + " &nbsp; / &nbsp; " + ink(note, BLUE))
        self.control.setText(self.agv.text())
        if self.version != m.history_version:
            self.version = m.history_version
            entries = []
            for r in rows:
                duration = "—" if r["seconds"] is None else str(r["seconds"]) + "초"
                shade = GREEN if r["state"] == "COMPLETED" else GOLD if not r["ended"] else RED
                entries.append(f'{ink(r["state"], shade)} &nbsp; {r["target"]} · {r["code"]} · {r["action"]}'
                               f' &nbsp; {duration} &nbsp; {escape(r["reason"] or "")}<br>'
                               f'고장 {local(r["detected"])} &nbsp; 시작 {local(r["started"])} &nbsp; 종료 {local(r["ended"])}'
                               f'<br>{ink("ID " + r["task"], GRAY, 13)}<hr>')
            self.history.setHtml("".join(entries) or "등록된 작업 없음")
