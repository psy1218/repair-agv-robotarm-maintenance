"""LCD presentation. The scheduler is the sole owner of control and task transitions."""
from collections import deque
from datetime import datetime, timezone
from html import escape
from math import atan2, degrees, hypot
from time import monotonic

from common.constants import TASKS
from central.mock_readings import FIELDS
from central.dashboard import QtCore, QtGui, QtWidgets as W

Qt = QtCore.Qt
BG, BOX, EDGE, INK = "#0a1322", "#14233a", "#294261", "#eef5ff"
GREEN, RED, GOLD, BLUE, GRAY = "#49e1ae", "#ff737f", "#ffce66", "#65b5ff", "#9aacc4"
PHASES = ("대기", "배정", "이동", "도킹", "작업", "검증", "완료")
STEPS = dict(DISPATCHED=1, NAVIGATING=2, DOCKING=3, WORK_READY=3, REPAIRING=4,
             VERIFYING=5, COMPLETED=6)
WORDS = dict(NORMAL="정상", FAULT="고장", IDLE="대기 중", QUEUED="대기열 등록", DISPATCHED="작업 배정",
             NAVIGATING="이동 중", DOCKING="도킹 중", WORK_READY="작업 준비 완료", REPAIRING="작업 중",
             VERIFYING="센서 확인 중", COMPLETED="완료", FAILED="실패", ABORTED="중단", SUPPRESSED="중복")
JOBS = dict(RESET="버튼 리셋", CLEAN="표면 청소")
NAMES = {"EQ-01": "보호 정지 설비", "EQ-02": "검사창 설비"}
# Display only. The scheduler log and the database keep the original text.
PHRASES = (
    ("sensor recovery confirmed", "센서 정상 복구 확인"), ("sensor recovery timeout", "센서가 복구되지 않음"),
    ("equipment heartbeat timeout", "설비 신호 끊김"), ("AGV status timeout", "AGV 신호 끊김"),
    ("fault stale, changed or invalid", "고장 신호가 만료되거나 바뀜"), ("VERIFY publish failed", "검증 결과 전송 실패"),
    ("Live IDLE after VERIFY", "AGV 대기 복귀"), ("AGV task mismatch", "AGV 작업 번호 불일치"),
    ("Manual move blocked", "수동 이동 차단"), ("Wait for live IDLE", "AGV 대기 상태 확인 필요"),
    ("no IDLE after VERIFY", "AGV 대기 복귀 미확인"), ("MQTT disconnected", "통신 끊김"), ("MQTT connected", "통신 연결"), ("connection changed", "통신 상태 변경"),
    ("equipment reboot", "설비 재시작"), ("central restart", "관제 재시작"), ("manual conflict", "수동 조작과 충돌"),
    ("fault changed", "고장 정보 변경"), ("Mock task failed", "모의 작업 실패"), ("ACK timeout", "AGV 응답 없음"),
    ("task timeout", "작업 시간 초과"), ("publish failed", "전송 실패"), ("AGV offline", "AGV 연결 끊김"),
    ("AGV reboot", "AGV 재시작"), ("Stale/future", "만료된 메시지"), ("Rejected", "메시지 거부"),
    ("fault EQ", "고장 발생 EQ"), ("submitted", "명령 전송"), ("operator", "운영자 정지"), ("shutdown", "관제 종료"),
    ("LWT", "AGV 연결 끊김"), ("ACK", "AGV 명령 수락"), ("VERIFY ", "검증 결과 "), ("RESET ", "버튼 리셋 "),
    ("CLEAN ", "표면 청소 "), ("FORWARD", "전진"), ("BACKWARD", "후진"), ("LEFT", "좌회전"), ("RIGHT", "우회전"))
COLORS = {"빨강": "#ec545f", "파랑": "#458cff", "보라": "#ab77f5",
          "초록": "#47ba87", "주황": "#ff9145", "노랑": "#f7ce52"}
STYLE = """
QWidget {background:#0a1322;color:#eef5ff;font-size:15px;}
QLabel {background:transparent;}
QLabel#box,QPlainTextEdit,QTextBrowser {background:#14233a;border:1px solid #294261;
 border-radius:9px;padding:6px;}
QTabWidget::pane {border:0;}
QTabBar::tab, QPushButton {background:#1c304b;font-weight:bold;border:1px solid #2c4361;
 border-radius:7px;padding:0 9px;margin-right:3px;min-height:44px;}
QTabBar::tab {font-size:14px;}
QTabBar::tab:selected,QPushButton:pressed,QPushButton:checked {background:#145ed4;border-color:#519aff;}
QPushButton#stop {background:#c32942;border:1px solid #ff7281;font-size:19px;min-width:94px;}
QPushButton#stop:pressed {background:#90132b;}
QPushButton#resume {background:#8a6410;border:1px solid #ffce66;font-size:16px;min-width:88px;}
QPushButton#resume:disabled {background:#2a3342;border-color:#46536a;color:#9aacc4;}
QPushButton#trial {background:#4a3a12;border-color:#ffce66;}
QPushButton#record {background:#4a1a26;border-color:#ff737f;}
QScrollBar:vertical {width:22px;}
"""


def korean(text):
    for source, target in PHRASES:
        text = text.replace(source, target)
    return " ".join(WORDS.get(word, word) for word in text.split(" "))


def local(value):
    """UTC wire time to the same local clock as the header."""
    if not value:
        return "—"
    utc = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return utc.astimezone().strftime("%m-%d %H:%M:%S")


def label(box=False):
    widget = W.QLabel()
    widget.setTextFormat(Qt.RichText)
    widget.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
    if box:
        widget.setObjectName("box")
    return widget


def ink(text, color, size=15):
    return f'<span style="color:{color};font-size:{size}px;font-weight:600">{escape(str(text))}</span>'


def page(tabs, name):
    widget = W.QWidget()
    tabs.addTab(widget, name)
    layout = W.QVBoxLayout(widget)
    layout.setContentsMargins(0, 6, 0, 0)
    layout.setSpacing(6)
    return layout


def percent(m, target):
    frame = m.equipment.get(target) or {}
    value = frame.get("sensor_data", {}).get(m.cfg.get("contamination_key", "contamination"))
    return float(value) if type(value) in (float, int) and 0 <= value <= 100 else None


def look(m, target):
    """One reading of an equipment for every page: word, color and icon always travel together."""
    frame = m.equipment.get(target) or m.retained.get(f"repair/equipment/{target}/status", {})
    source = m.sensor_source(target)
    fault = frame.get("status") == "FAULT"
    if source != "LIVE":
        word, color, icon = {"STALE": "신호 끊김", "RETAIN": "저장된 값"}.get(source, "미수신"), GRAY, "?"
    elif not frame["sensor_valid"]:
        word, color, icon = "센서 무효", GOLD, "!"
    else:
        word, color, icon = ("고장", RED, "!") if fault else ("정상", GREEN, "✓")
    return dict(word=word, color=color, icon=icon, live=source == "LIVE", source=source, fault=fault,
                code=frame.get("error_code") or "", data=frame.get("sensor_data", {}),
                received=local(m.received.get(target))[-8:],
                sensor="미확인" if source != "LIVE" else "유효" if frame["sensor_valid"] else "무효")


class Canvas(W.QWidget):
    """Painting helpers. Subclasses only draw what the model already knows."""
    clicked = QtCore.Signal()

    def __init__(self, model, height=0):
        super().__init__()
        self.m = model
        self.setMinimumHeight(height)

    def paintEvent(self, event):
        self.p = QtGui.QPainter(self)
        self.p.setRenderHint(QtGui.QPainter.Antialiasing)
        try:
            self.draw(self.width(), self.height())
        finally:
            self.p.end()

    def box(self, x, y, w, h, fill=BOX, edge=EDGE, width=1):
        self.p.setBrush(QtGui.QColor(fill))
        self.p.setPen(QtGui.QPen(QtGui.QColor(edge), width))
        self.p.drawRoundedRect(QtCore.QRectF(x+width/2, y+width/2, w-width, h-width), 9, 9)

    def text(self, x, y, w, h, text, size=15, color=INK, bold=False, align=Qt.AlignLeft):
        font = QtGui.QFont(self.font())
        font.setPixelSize(size)
        font.setBold(bold)
        self.p.setFont(font)
        self.p.setPen(QtGui.QColor(color))
        shown = QtGui.QFontMetrics(font).elidedText(str(text), Qt.ElideRight, int(w))
        self.p.drawText(QtCore.QRect(int(x), int(y), int(w), int(h)), int(align | Qt.AlignVCenter), shown)

    def tick(self, cx, cy, size, color):
        """Drawn, because the check mark glyph is missing from some Korean fonts."""
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor(color), max(2, size/5), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self.p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(cx+dx*size, cy+dy*size)
                                             for dx, dy in ((-.45, 0), (-.12, .34), (.48, -.34))]))

    def badge(self, cx, cy, r, look):
        self.p.setPen(Qt.NoPen)
        self.p.setBrush(QtGui.QColor(look["color"]))
        self.p.drawEllipse(QtCore.QPointF(cx, cy), r, r)
        if look["icon"] == "✓":
            self.tick(cx, cy, r, BG)
        else:
            self.text(cx-r, cy-r, 2*r, 2*r, look["icon"], int(r*1.25), BG, True, Qt.AlignHCenter)

    def gauge(self, cx, cy, r, value, color, size, top=100, digits=0, marks=()):
        area = QtCore.QRectF(cx-r, cy-r, 2*r, 2*r)
        self.p.setBrush(Qt.NoBrush)
        width = max(8, r//5)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#2a405e"), width, Qt.SolidLine, Qt.FlatCap))
        self.p.drawArc(area, 225*16, -270*16)
        if value is not None:
            self.p.setPen(QtGui.QPen(QtGui.QColor(color), width, Qt.SolidLine, Qt.FlatCap))
            self.p.drawArc(area, 225*16, int(-270*16*min(value, top)/top))
        for mark, shade in marks:
            self.p.setPen(QtGui.QPen(QtGui.QColor(shade), width+6, Qt.SolidLine, Qt.FlatCap))
            self.p.drawArc(area, int((225-270*mark/top+1)*16), -2*16)
        self.text(cx-r, cy-size, 2*r, 2*size, "—" if value is None else f"{value:.{digits}f}%", size, INK, True, Qt.AlignHCenter)
        self.text(cx-r, cy+r*.55, 2*r, 20, "오염도", 13, GRAY, False, Qt.AlignHCenter)

    def mouseReleaseEvent(self, event):
        if self.rect().contains(event.pos()):
            self.clicked.emit()


class AgvPanel(Canvas):
    def draw(self, w, h):
        m, a, task = self.m, self.m.agv or {}, self.m.active
        live = bool(a and m.connected and m.fresh(a))
        stage = m.stage if task else a.get("state")
        self.box(0, 0, w, h)
        self.text(14, 6, 76, 26, "AGV-01", 17, INK, True)
        word = WORDS.get(stage, "—") if live else "연결 안 됨"
        self.text(92, 6, 150, 26, "● " + word, 17, (BLUE if task else GREEN) if live else GRAY, True)
        area = a.get("current_area") or "—"
        where = f"위치 {area}"
        if task:
            goal = task["equipment_id"]
            where = (goal + " 도착" if area == goal else where + "   →   " + goal) + "   ·   " + JOBS[TASKS[goal][1]]
        self.text(236, 6, w-236-(150 if task and m.acked else 292), 26, where, 15)
        rows = m.history()
        last = rows[0] if rows else {}
        if m.control == "HOLD":
            note, color = "일시 정지 · 위의 다시 시작을 누르세요", GOLD
        elif m.wait_idle_until is not None:
            note, color = "복구 확인 · AGV 대기 복귀 중", BLUE
        elif task:
            note = ("" if m.acked else "AGV 응답 대기 · ") + f"남은 시간 {max(0, int(m.deadline-m.clock()))}초"
            color = BLUE
        else:
            note, color = "고장 발생 시 자동 출동" if m.control == "AUTO" else "수동 제어 중", GRAY
        self.text(w-280, 6, 266, 26, note, 14, color, True, Qt.AlignRight)
        index = STEPS.get(stage, 0) if task else 6*int(last.get("state") == "COMPLETED" and not m.queue)
        size = (w-28)/7
        for i, name in enumerate(PHASES):
            x = 14+i*size
            now, done = i == index, i < index
            fill = ("#087758" if i == 6 else "#1566cf") if now else "#1d4a4a" if done else "#1b2f49"
            self.box(x, 38, size-5, h-48, fill, "#8fc4ff" if now and i != 6 else fill)
            ticked = done or (now and i == 6)
            if ticked:
                self.tick(x+20, 38+(h-48)/2, 13, GREEN if done else INK)
            self.text(x+(18 if ticked else 0), 38, size-5-(18 if ticked else 0), h-48, name, 16,
                      INK if now or done else GRAY, now, Qt.AlignHCenter)


class Kpis(Canvas):
    def draw(self, w, h):
        s = self.m.stats()
        items = (("오늘 완료", f'{s["done"]}건'), ("성공률", "—" if s["rate"] is None else f'{s["rate"]}%'),
                 ("평균 복구 시간", "—" if s["seconds"] is None else f'{s["seconds"]}초'),
                 ("대기 작업", f"{len(self.m.queue)}건"))
        size = (w+8)/4
        for i, (name, value) in enumerate(items):
            self.box(i*size, 0, size-8, h)
            self.text(i*size+12, 0, 100, h, name, 14, GRAY)
            self.text(i*size+80, 0, size-100, h, value, 23, INK, True, Qt.AlignRight)


class Detail(Canvas):
    SIGNALS = (("trip", "고장 입력", "감지", "없음"), ("reset", "리셋 버튼", "눌림", "안 눌림"),
               ("safe", "복구 허가", "허가", "불가"), ("healthy", "회로 상태", "정상", "이상"))

    def __init__(self, model, target, samples, uptime):
        super().__init__(model, 280)
        self.target, self.samples, self.uptime = target, samples, uptime
        self.live, self.large, self.compare = None, False, False
        self.tiles = QtCore.QRectF()

    def connect_camera(self, view, feed):
        self.live = view(self.m, feed, self)
        self.live.clicked.connect(self.resize_camera)
        self.place()
        self.live.show()

    def resize_camera(self):
        """Tap the picture to fill the right side, tap again to return."""
        self.large = not self.large
        self.place()
        self.update()

    def resizeEvent(self, event):
        self.place()

    def mouseReleaseEvent(self, event):
        """Tap the cleaning photos to compare them large, tap again to return."""
        if self.live and self.tiles.contains(QtCore.QPointF(event.pos())):
            self.compare = not self.compare
            self.live.setVisible(not self.compare)
            self.update()

    def place(self):
        if self.live:
            wide = self.width()-260
            top = 0 if self.large else 62
            self.live.setGeometry(260, top, int(wide if self.large else wide*.64), self.height()-top)

    def draw(self, w, h):
        s, left = look(self.m, self.target), 250
        card = self.live.card() if self.live else None
        if card:
            s.update(card)
        self.box(0, 0, left, h, "#3a1826" if s["live"] and s["fault"] else BOX, s["color"] if s["live"] else EDGE, 2)
        self.text(16, 8, left-32, 28, self.target + "  " + NAMES[self.target], 17, INK, True)
        if card:
            fault, recover = self.live.limits
            self.gauge(left/2, 112, 62, card["value"], card["color"], 32, self.live.TOP, 1,
                       ((recover, GREEN), (fault, RED)))
        elif self.target == "EQ-02":
            self.gauge(left/2, 112, 62, percent(self.m, self.target) if s["live"] else None, s["color"], 32)
        else:
            self.badge(left/2, 108, 52, s)
        self.text(16, 178, left-32, 38, s["word"] + ("  " + s["code"] if s["fault"] else ""), 27, s["color"], True, Qt.AlignHCenter)
        self.text(16, 216, left-32, 22, card["note"] if card else ("필요 작업  " if s["live"] and s["fault"] else "로봇 작업  ") + JOBS[TASKS[self.target][1]], 15, INK, False, Qt.AlignHCenter)
        self.text(16, h-32, left-32, 22, "카메라 · 고장 {:g}% 정상 {:g}%".format(*self.live.limits) if card
                  else f'센서 {s["sensor"]} · 수신 {s["received"]}', 13, GRAY, False, Qt.AlignHCenter)
        x, wide = left+10, w-left-10
        self.metrics(x, 0, wide, 56)
        mock = [field for field in FIELDS[self.target] if s["live"] and type(s["data"].get(field[0])) in (int, float)]
        if self.target == "EQ-01":
            self.signals(x, 62, wide, 92, s)
            top = 160
            if mock:
                for i, field in enumerate(mock):
                    self.reading(x+i*(wide+6)/2, top, (wide-6)/2, 72, field, s["data"][field[0]])
                top += 78
            self.recent(x, top, wide, h-top)
        elif self.live and self.compare:
            self.photos(x, 62, wide, h-62)
        elif self.live:
            # The real picture replaces the example lux and temperature values.
            at = x+int(wide*.64)+6
            part, row = x+wide-at, (h-68)*.52
            self.live_trend(at, 62, part, row)
            self.photos(at, 68+row, part, h-68-row)
        else:
            row, part = (h-68)/2, wide*.62 if mock else wide
            self.trend(x, 62, part, row)
            for i, field in enumerate(mock):
                self.reading(x+part+6, 62+i*(row+6)/2, wide-part-6, (row-6)/2, field, s["data"][field[0]])
            self.camera(x, 68+row, wide, h-68-row)

    def metrics(self, x, y, w, h):
        """Computed from received states and recorded tasks, not from example values."""
        stats, (normal, total) = self.m.stats(self.target), self.uptime
        items = (("가동률", "—" if total < 1 else f"{100*normal/total:.0f}%"), ("오늘 고장", f'{stats["faults"]}회'),
                 ("평균 복구", "—" if stats["seconds"] is None else f'{stats["seconds"]}초'))
        size = (w+6)/3
        for i, (name, value) in enumerate(items):
            self.box(x+i*size, y, size-6, h)
            self.text(x+i*size+12, y, 70, h, name, 13, GRAY)
            self.text(x+i*size+72, y, size-90, h, value, 22, INK, True, Qt.AlignRight)

    def reading(self, x, y, w, h, field, value):
        _, name, unit, digits, (low, high) = field
        self.box(x, y, w, h)
        self.text(x+12, y+4, w-60, 20, name, 13, GRAY)
        self.p.setBrush(QtGui.QColor("#4a3a12"))
        self.p.setPen(QtGui.QPen(QtGui.QColor(GOLD), 1))
        self.p.drawRoundedRect(QtCore.QRectF(x+w-44, y+6, 34, 17), 4, 4)
        self.text(x+w-44, y+6, 34, 17, "모의", 11, GOLD, True, Qt.AlignHCenter)
        inside = low <= value <= high
        self.text(x+12, y+h-32, w*.5, 28, f"{value:.{digits}f} {unit}", 19, INK if inside else RED, True)
        self.text(x+w*.45, y+h-30, w*.55-12, 24, f"정상 {low:g}~{high:g}", 12, GRAY, False, Qt.AlignRight)

    def signals(self, x, y, w, h, s):
        self.box(x, y, w, h)
        self.text(x+14, y+4, w-28, 22, "입력 신호", 14, GRAY, True)
        size = (w-20)/4
        for i, (key, name, on, off) in enumerate(self.SIGNALS):
            value = s["data"].get(key) if s["live"] else None
            shown = "—" if value is None else on if value else off
            self.box(x+14+i*size, y+28, size-8, h-36, "#1b2f49", "#1b2f49")
            self.text(x+14+i*size, y+31, size-8, 20, name, 13, GRAY, False, Qt.AlignHCenter)
            bad = value is not None and ((key == "trip" and value) or (key in ("safe", "healthy") and not value))
            self.text(x+14+i*size, y+51, size-8, 28, shown, 18, RED if bad else INK, True, Qt.AlignHCenter)

    def recent(self, x, y, w, h):
        self.box(x, y, w, h)
        self.text(x+14, y+4, w-28, 22, "최근 작업", 14, GRAY, True)
        rows = [r for r in self.m.history() if r["target"] == self.target][:max(1, int(h-30)//28)]
        for i, r in enumerate(rows):
            top = y+28+i*28
            good = r["state"] == "COMPLETED"
            color = GREEN if good else GOLD if not r["ended"] else RED
            self.text(x+14, top, 110, 26, "● " + WORDS.get(r["state"], r["state"]), 15, color, True)
            self.text(x+124, top, 130, 26, local(r["detected"]), 14)
            self.text(x+262, top, 60, 26, "" if r["seconds"] is None else f'{r["seconds"]}초', 14)
            self.text(x+320, top, w-334, 26, korean(r["reason"] or ""), 14, GRAY)
        if not rows:
            self.text(x+14, y+28, w-28, 26, "아직 작업이 없습니다", 14, GRAY)

    def live_trend(self, x, y, w, h):
        """Every measured frame. Gray is not confirmed yet, a gap means nothing could be measured."""
        self.box(x, y, w, h)
        self.text(x+14, y+4, w-28, 24, "오염도 추이", 15, GRAY, True)
        self.text(x+w-84, y+4, 72, 24, f"{self.live.WINDOW}초", 12, GRAY, False, Qt.AlignRight)
        now, span = monotonic(), self.live.WINDOW
        points = [p for p in list(self.live.samples) if now-p[0] <= span]
        values = [v for _, v, _ in points if v is not None]
        full = next((f for f in (5, 10, 20, 50) if max(values, default=0) <= f*.95), 100)
        left, top, wide, tall = x+32, y+36, w-88, h-50
        spot = lambda t, v: QtCore.QPointF(left+wide*(1-(now-t)/span), top+tall*(1-v/full))
        for value in (0, full):
            at = spot(now, value).y()
            self.p.setPen(QtGui.QPen(QtGui.QColor(EDGE), 1))
            self.p.drawLine(QtCore.QPointF(left, at), QtCore.QPointF(left+wide, at))
            self.text(x+4, at-9, 24, 18, value, 12, GRAY, False, Qt.AlignRight)
        at = spot(now, self.live.limits[0]).y()
        self.p.setPen(QtGui.QPen(QtGui.QColor(RED), 1, Qt.DashLine))
        self.p.drawLine(QtCore.QPointF(left, at), QtCore.QPointF(left+wide, at))
        for a, b in zip(points, points[1:]):
            if a[1] is not None and b[1] is not None and b[0]-a[0] <= 1:
                self.p.setPen(QtGui.QPen(QtGui.QColor(BLUE if a[2] and b[2] else GRAY), 2))
                self.p.drawLine(spot(*a[:2]), spot(*b[:2]))
        if points and points[-1][1] is not None and now-points[-1][0] <= 1:
            t, value, sure = points[-1]
            color, end = BLUE if sure else GRAY, spot(t, value)
            self.p.setPen(Qt.NoPen)
            self.p.setBrush(QtGui.QColor(color))
            self.p.drawEllipse(end, 4, 4)
            self.text(left+wide+6, end.y()-11, 50, 22, f"{value:.1f}%", 14, INK if sure else GRAY, True)
        elif not values:
            self.text(left, top, wide+44, tall, "측정값 없음", 13, GRAY, False, Qt.AlignHCenter)

    def trend(self, x, y, w, h):
        self.box(x, y, w, h)
        self.text(x+14, y+4, w-28, 24, "오염도 추이 (%)", 15, GRAY, True)
        left, top, wide, tall = x+46, y+34, w-104, h-60
        points = list(self.samples)
        if len(points) < 2:
            self.text(left, top, wide, tall, "신호 수집 중", 14, GRAY, False, Qt.AlignHCenter)
            return
        for value in (0, 50, 100):
            at = top+tall*(1-value/100)
            self.p.setPen(QtGui.QPen(QtGui.QColor(EDGE), 1))
            self.p.drawLine(QtCore.QPointF(left, at), QtCore.QPointF(left+wide, at))
            self.text(x+8, at-9, 32, 18, value, 12, GRAY, False, Qt.AlignRight)
        start, end = points[0][0], points[-1][0]
        spots = [QtCore.QPointF(left+wide*(t-start)/max(1, end-start), top+tall*(1-v/100)) for t, v in points]
        self.p.setPen(QtGui.QPen(QtGui.QColor(BLUE), 2))
        self.p.setBrush(Qt.NoBrush)
        self.p.drawPolyline(QtGui.QPolygonF(spots))
        self.p.setBrush(QtGui.QColor(BLUE))
        self.p.drawEllipse(spots[-1], 4, 4)
        self.text(left+wide+8, spots[-1].y()-11, 48, 22, f"{points[-1][1]:.0f}%", 15, INK, True)
        clock = lambda t: datetime.fromtimestamp(t).strftime("%H:%M:%S")
        self.text(left, top+tall+4, 80, 18, clock(start), 12, GRAY)
        self.text(left+wide-80, top+tall+4, 80, 18, clock(end), 12, GRAY, False, Qt.AlignRight)

    def photos(self, x, y, w, h):
        """Taken from confirmed verdicts only. Cropped to the inspected area."""
        self.tiles = QtCore.QRectF(x, y, w, h)
        size, big = (w+6)/2, self.compare
        for i, (name, photo) in enumerate(zip(("청소 전", "청소 후"), self.live.photos)):
            left = x+i*size
            self.box(left, y, size-6, h, "#0d192b")
            self.text(left, y+3, size-6, 22, name, 16 if big else 13, INK, True, Qt.AlignHCenter)
            room = QtCore.QRectF(left+5, y+26, size-16, h-(54 if big else 46))
            if photo is None:
                self.text(left, y+26, size-6, h-32, "사진 없음" if i == 0 or not self.live.photos[0] else "청소 대기",
                          12, GRAY, False, Qt.AlignHCenter)
                continue
            image, at, value = photo
            fit = QtCore.QSizeF(image.size()).scaled(room.size(), Qt.KeepAspectRatio)
            self.p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            self.p.drawImage(QtCore.QRectF(room.center().x()-fit.width()/2, room.center().y()-fit.height()/2,
                                           fit.width(), fit.height()), image)
            self.text(left, y+h-(26 if big else 19), size-6, 24 if big else 17,
                      f"{at}  ·  오염 {value:.1f}%" if big else f"{value:.1f}%", 14 if big else 12,
                      GREEN if i else RED, True, Qt.AlignHCenter)

    def camera(self, x, y, w, h):
        # No frame source yet. Never draw a stand-in picture that could pass for the real window.
        self.box(x, y, w, h)
        self.text(x+14, y+4, w-28, 24, "검사창 카메라", 15, GRAY, True)
        size = (w-20)/3
        for i, name in enumerate(("실시간", "청소 전", "청소 후")):
            self.box(x+14+i*size, y+28, size-8, h-36, "#0d192b")
            self.text(x+14+i*size, y+31, size-8, 24, name, 14, INK, True, Qt.AlignHCenter)
            self.text(x+14+i*size, y+52, size-8, h-64, "카메라 미연결", 13, GRAY, False, Qt.AlignHCenter)


class Map(Canvas):
    def draw(self, w, h):
        m, mapping = self.m, self.m.cfg.get("zones", {})
        half = w*.4
        self.box(0, 0, half-5, h)
        self.text(14, 6, half-28, 24, "맵 986 × 986 mm", 15, GRAY, True)
        side = min(h-118, half-40)
        p = self.p
        p.save()
        p.translate((half-side)/2, 36)
        p.scale(side/986, side/986)
        p.fillRect(0, 0, 986, 986, QtGui.QColor("#dae3eb"))
        p.setBrush(Qt.NoBrush)
        for color, data in mapping.items():
            if color in COLORS and data.get("center_mm"):
                x, y = data["center_mm"]
                p.fillRect(int(x-75), int(y-75), 150, 150, QtGui.QColor(COLORS[color]))
        p.setPen(QtGui.QPen(QtGui.QColor("#101820"), 20))
        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(*point) for point in RING]))
        p.restore()
        for i, (color, shade) in enumerate(COLORS.items()):
            x, y = 16+(i % 3)*(half-28)/3, h-70+(i//3)*30
            p.fillRect(int(x), int(y+5), 16, 16, QtGui.QColor(shade))
            self.text(x+22, y, (half-28)/3-24, 26, color + " " + (mapping.get(color, {}).get("area") or "통과"), 13)

        x0, wide = half+5, w-half-5
        self.box(x0, 0, wide, h)
        self.text(x0+14, 6, wide-28, 24, "AGV 이동 구역", 15, GRAY, True)
        a, task = m.agv or {}, m.active
        live = bool(a and m.connected and m.fresh(a))
        area = a.get("current_area") if live else None
        goal = task["equipment_id"] if task else None
        nodes = {"EQ-01": (x0+wide*.2, h*.32), "EQ-02": (x0+wide*.8, h*.32), "HOME": (x0+wide*.5, h*.7)}
        spot = lambda key: QtCore.QPointF(*nodes[key])
        for start, end in (("HOME", "EQ-01"), ("HOME", "EQ-02"), ("EQ-01", "EQ-02")):
            active = {start, end} == {area, goal}
            p.setPen(QtGui.QPen(QtGui.QColor(BLUE if active else "#304a6b"), 7 if active else 4))
            p.drawLine(spot(start), spot(end))
        for key, (x, y) in nodes.items():
            here, state = key == area, look(m, key) if key in TASKS else None
            edge = BLUE if here or key == goal else state["color"] if state else "#4a6588"
            self.box(x-54, y-31, 108, 62, "#1566cf" if here else "#1b2f49", edge, 3)
            self.text(x-52, y-28, 104, 28, key, 17, INK, True, Qt.AlignHCenter)
            note = "AGV 위치" if here else "목적지" if key == goal else state["word"] if state else "대기 장소"
            self.text(x-52, y-2, 104, 26, note, 14, INK if here or key == goal else state["color"] if state else GRAY,
                      True, Qt.AlignHCenter)
        status = "AGV 신호 대기" if not live else (
            f'{WORDS.get(m.stage, m.stage)}   ·   {goal + " 도착" if area == goal else (area or "구역 사이") + " → " + goal}' if task else f'대기 중   ·   {area or "위치 미확인"}')
        self.text(x0+14, h-58, wide-28, 26, status, 16, BLUE if task and live else INK, True, Qt.AlignHCenter)
        self.text(x0+14, h-30, wide-28, 20, "AGV가 보고한 구역 기준 · 실시간 좌표 아님", 13, GRAY, False, Qt.AlignHCenter)


def trace(path, count):
    points = [path.pointAtPercent(i/count) for i in range(count+1)]
    return [(point.x(), point.y()) for point in points]


def ring_path():
    """Main loop in map mm, clockwise from the red zone. The branches are covered on the real map."""
    low, high, r = 150, 836, 135
    path = QtGui.QPainterPath(QtCore.QPointF(low, 682))
    path.lineTo(low, low+r)
    path.arcTo(low, low, 2*r, 2*r, 180, -90)
    path.lineTo(high-r, low)
    path.arcTo(high-2*r, low, 2*r, 2*r, 90, -90)
    path.lineTo(high, high-r)
    path.arcTo(high-2*r, high-2*r, 2*r, 2*r, 0, -90)
    path.lineTo(low+r, high)
    path.arcTo(low, high-2*r, 2*r, 2*r, 270, -90)
    path.closeSubpath()
    return path


RING = trace(ring_path(), 240)


class Factory(Canvas):
    """Isometric plant map. Placement and routes are schematic.

    The AGV is drawn only at a zone it reported. While it travels, the route is animated
    instead of the vehicle. Outlined machines are plans: no state, never counted."""
    TRACK = (2.3, 7.7)
    STOPS = {"HOME": (7.7, 7.7), "EQ-01": (2.3, 4.8), "EQ-02": (4.8, 2.3)}
    CORNERS = {("HOME", "EQ-01"): (2.3, 7.7), ("HOME", "EQ-02"): (7.7, 2.3), ("EQ-01", "EQ-02"): (2.3, 2.3)}
    PLANS = ((.5, .5, "비전 검사기"), (.3, 7.2, "컨베이어"), (7.2, .3, "부품 공급기"), (8.4, 4.4, "포장기"))

    def __init__(self, model, open_detail):
        super().__init__(model, 200)
        self.open_detail, self.spots = open_detail, {}
        self.camera = None

    def look(self, target):
        """EQ-02 follows its real camera when there is one. A mock fault stays visible and labelled."""
        s = look(self.m, target)
        if target != "EQ-02" or self.camera is None:
            value = percent(self.m, target) if target == "EQ-02" and s["live"] else None
            return dict(s, name=NAMES[target], extra=f"오염 {value:.0f}%" if value is not None
                        else s["code"] if s["live"] and s["fault"] else "")
        card = self.camera.card()
        shown = dict(s, name="검사창 · 카메라", extra="")
        if s["live"] and s["fault"] and not card["fault"]:
            shown["extra"] = "모의 E202"
        else:
            shown.update(card)
            if card["value"] is not None and card["word"] != "판정 보류":
                shown["extra"] = f'오염 {card["value"]:.1f}%'
        return shown

    def mouseReleaseEvent(self, event):
        for target, areas in self.spots.items():
            if any(area.contains(QtCore.QPointF(event.pos())) for area in areas):
                self.open_detail(target)
                return

    def at(self, x, y, z=0):
        return QtCore.QPointF(self.cx+(x-y)*self.a, self.top+(x+y)*self.b-z*self.a)

    def shape(self, points, fill=None, edge=None, width=1.0, style=Qt.SolidLine):
        self.p.setBrush(QtGui.QColor(fill) if fill else Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor(edge), width, style) if edge else Qt.NoPen)
        self.p.drawPolygon(QtGui.QPolygonF([self.at(*point) for point in points]))

    def block(self, x, y, dx, dy, z, base, color, ghost=False):
        """Visible faces of a box: toward +y, toward +x, and the top."""
        x2, y2, z2 = x+dx, y+dy, base+z
        faces = (((x, y2, base), (x2, y2, base), (x2, y2, z2), (x, y2, z2)),
                 ((x2, y, base), (x2, y2, base), (x2, y2, z2), (x2, y, z2)),
                 ((x, y, z2), (x2, y, z2), (x2, y2, z2), (x, y2, z2)))
        for face, shade in zip(faces, (150, 190, 100)):
            if ghost:
                self.shape(face, "#12203a", "#58708f", 1.2, Qt.DashLine)
            else:
                self.shape(face, QtGui.QColor(color).darker(shade).name(), "#0a1322", 1)

    def glow(self, point, radius, color, strength):
        shade = QtGui.QRadialGradient(point, radius)
        inner, outer = QtGui.QColor(color), QtGui.QColor(color)
        inner.setAlpha(int(strength))
        outer.setAlpha(0)
        shade.setColorAt(0, inner)
        shade.setColorAt(1, outer)
        self.p.setPen(Qt.NoPen)
        self.p.setBrush(QtGui.QBrush(shade))
        self.p.drawEllipse(point, radius, radius*.75)

    def machine(self, target, s, pulse):
        color = s["color"]
        alarm = s["live"] and s["fault"]
        if target == "EQ-01":
            x, y, dx, dy = .3, 3.8, 1.3, 2
        else:
            x, y, dx, dy = 3.8, .3, 2, 1.3
        self.glow(self.at(x+dx/2, y+dy/2), self.a*2.7, color, (90+110*pulse) if alarm else 70)
        self.block(x, y, dx, dy, .35, 0, "#50688a")
        self.block(x+.1, y+.1, dx-.2, dy-.2, 1.25, .35, "#8ea6c6")
        if target == "EQ-01":  # operator panel with the reset button
            f = x+dx-.1
            self.shape(((f, y+.4, .7), (f, y+1.6, .7), (f, y+1.6, 1.4), (f, y+.4, 1.4)), "#16263f", "#c9d8ec", 1)
            self.p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 1))
            self.p.setBrush(QtGui.QColor("#ff4f5e"))
            self.p.drawEllipse(self.at(f, y+1, 1.05), self.a*.2, self.a*.24)
        else:  # inspection window
            f = y+dy-.1
            self.shape(((x+.35, f, .65), (x+1.65, f, .65), (x+1.65, f, 1.45), (x+.35, f, 1.45)), "#a9e2ff", "#eef7ff", 1.5)
            if alarm:
                self.p.setPen(Qt.NoPen)
                self.p.setBrush(QtGui.QColor("#5a4630"))
                for sx, z, r in ((.75, 1.1, .2), (1.15, .95, .14), (1.35, 1.2, .1)):
                    self.p.drawEllipse(self.at(x+sx, f, z), self.a*r, self.a*r)
        lamp = self.at(x+.4, y+.4, 2.25)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#c9d8ec"), 2))
        self.p.drawLine(self.at(x+.4, y+.4, 1.6), lamp)
        self.glow(lamp, self.a*.95, color, (120+130*pulse) if alarm else 130)
        self.p.setBrush(QtGui.QColor(color))
        self.p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 1))
        self.p.drawEllipse(lamp, self.a*.2, self.a*.2)
        return QtCore.QRectF(self.at(x, y+dy).x(), lamp.y()-6, (dx+dy)*self.a, self.at(x+dx, y+dy).y()-lamp.y()+6)

    def vehicle(self, x, y):
        self.glow(self.at(x, y), self.a*2, BLUE, 130)
        self.block(x-.55, y-.55, 1.1, 1.1, .16, .02, "#0f1a2b")
        self.block(x-.5, y-.5, 1, 1, .34, .18, "#3f8cff")
        # The arm folds sideways on screen so that it reads as an arm. It is not a live pose.
        joints = [self.at(x+d, y-d, z) for d, z in ((-.15, .5), (-.25, 1.15), (.3, 1.6), (.62, 1.05))]
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#ffb23e"), max(3, self.a*.17), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self.p.drawPolyline(QtGui.QPolygonF(joints))
        self.p.setPen(Qt.NoPen)
        self.p.setBrush(QtGui.QColor("#fff2d6"))
        for joint in joints[1:]:
            self.p.drawEllipse(joint, 2.4, 2.4)

    def route(self, start, goal):
        pair = (start, goal) if (start, goal) in self.CORNERS else (goal, start)
        points = QtGui.QPolygonF([self.at(*self.STOPS[start]), self.at(*self.CORNERS[pair]), self.at(*self.STOPS[goal])])
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#1c59ab"), self.a*.42, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self.p.drawPolyline(points)
        pen = QtGui.QPen(QtGui.QColor("#a5d3ff"), 3, Qt.CustomDashLine)
        pen.setDashPattern([3, 3])
        pen.setDashOffset(-self.m.utc()*5 % 6)
        self.p.setPen(pen)
        self.p.drawPolyline(points)

    def callout(self, x, y, w, target, s):
        alarm = s["live"] and s["fault"]
        self.box(x, y, w, 60, "#3a1826" if alarm else BOX, s["color"] if s["live"] else EDGE, 2)
        self.text(x+10, y+4, 56, 22, target, 15, INK, True)
        self.text(x+66, y+4, w-76, 22, s["name"], 12, GRAY)
        self.badge(x+22, y+41, 11, s)
        self.text(x+40, y+27, 84 if s["extra"] else w-50, 28, s["word"], 19, s["color"], True)
        self.text(x+w-84, y+27, 74, 28, s["extra"], 14, INK, True, Qt.AlignRight)
        return QtCore.QRectF(x, y, w, 60)

    def draw(self, w, h):
        m = self.m
        side = 178
        wide = w-side-8
        self.box(0, 0, wide, h, "#0d1829")
        self.b = (h-60)/20
        self.a = min(self.b*2.15, (wide-24)/20)
        self.cx, self.top = wide/2, 48
        pulse = abs(m.utc()*1.2 % 2-1)

        self.shape(((0, 0), (10, 0), (10, 10), (0, 10)), "#1a2b45", "#46618a", 1.5)
        for i in range(1, 10):
            self.p.setPen(QtGui.QPen(QtGui.QColor("#243956"), 1))
            self.p.drawLine(self.at(i, 0), self.at(i, 10))
            self.p.drawLine(self.at(0, i), self.at(10, i))
        near, far = self.TRACK
        ring = ((near, near), (far, near), (far, far), (near, far))
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#05090f"), self.a*.42, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self.p.drawPolygon(QtGui.QPolygonF([self.at(*point) for point in ring]))

        a, task = m.agv or {}, m.active
        live = bool(a and m.connected and m.fresh(a))
        area, goal = a.get("current_area") if live else None, task["equipment_id"] if task else None
        if area and goal and area != goal:
            self.route(area, goal)
        for key, (x, y) in self.STOPS.items():
            chosen = key in (area, goal)
            self.shape(((x-.6, y-.6), (x+.6, y-.6), (x+.6, y+.6), (x-.6, y+.6)),
                       "#1b4f94" if chosen else "#2b3f5e", BLUE if chosen else "#6985ab", 2)

        for x, y, name in sorted(self.PLANS, key=lambda plan: plan[0]+plan[1]):
            self.block(x, y, 1.3, 1.3, .9, 0, BOX, True)
        looks = {target: self.look(target) for target in TASKS}
        cards = {"EQ-01": (8, 8), "EQ-02": (wide-184, 8)}
        for target, s in looks.items():
            body = self.machine(target, s, pulse)
            x, y = cards[target]
            end = QtCore.QPointF(body.center().x(), body.top()+4)
            self.p.setPen(QtGui.QPen(QtGui.QColor(s["color"]), 1.5))
            self.p.drawLine(QtCore.QPointF(x+88, y+58), end)
            self.spots[target] = (self.callout(x, y, 176, target, s), body)
        for x, y, name in self.PLANS:
            spot = self.at(x+.65, y+.65, .9)
            self.text(spot.x()-45, spot.y()-9, 90, 18, name, 11, "#b4c4da", True, Qt.AlignHCenter)
        home = self.at(*self.STOPS["HOME"])
        if area:
            self.vehicle(*self.STOPS[area])
            spot = self.at(*self.STOPS[area])
            self.text(spot.x()-45, spot.y()+self.b*1.1, 90, 18, "AGV-01", 13, "#ffffff", True, Qt.AlignHCenter)
        if area != "HOME":
            self.text(home.x()-45, home.y()-9, 90, 18, "HOME", 12, INK, True, Qt.AlignHCenter)
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#7f97b8"), 1.2, Qt.DashLine))
        self.p.drawRect(QtCore.QRectF(11, h-35, 15, 10))
        self.text(32, h-38, 150, 16, "확장 예정 (미연동)", 11, GRAY)
        self.text(10, h-21, 170, 16, "배치와 경로는 개략도", 11, GRAY)
        if not area:
            self.text(wide-150, h-23, 140, 18, "AGV 구역 사이" if live else "AGV 신호 대기", 12, GOLD, True, Qt.AlignRight)

        stats = m.stats()
        items = (("오늘 완료", f'{stats["done"]}건'), ("성공률", "—" if stats["rate"] is None else f'{stats["rate"]}%'),
                 ("평균 복구", "—" if stats["seconds"] is None else f'{stats["seconds"]}초'), ("대기 작업", f"{len(m.queue)}건"))
        tall = (h+6)/4
        for i, (name, value) in enumerate(items):
            self.box(wide+8, i*tall, side, tall-6)
            self.text(wide+20, i*tall, 80, tall-6, name, 13, GRAY)
            self.text(wide+90, i*tall, side-94, tall-6, value, 24, INK, True, Qt.AlignRight)


class Pad(Canvas):
    """Joystick-shaped four-way pad. The contract has no speed or diagonal, so none is implied."""
    SIDES = (("RIGHT", "우회전", 0), ("FORWARD", "전진", 90), ("LEFT", "좌회전", 180), ("BACKWARD", "후진", 270))

    def __init__(self, model, window):
        super().__init__(model, 250)
        self.window_, self.held = window, None

    def place(self):
        return self.width()/2, self.height()/2, min(self.width(), self.height())/2-6

    def hit(self, x, y):
        cx, cy, r = self.place()
        far = hypot(x-cx, y-cy)
        if far > r:
            return None
        if far < r*.36:
            return "STOP"
        return self.SIDES[int(((degrees(atan2(cy-y, x-cx))+45) % 360)//90)][0]

    def press(self, direction):
        if direction == "STOP":
            self.m.stop()
        elif direction:
            self.window_.press_move(direction)
        self.held = direction
        self.update()

    def release(self):
        held, self.held = self.held, None
        if held and held != "STOP":
            self.window_.release_move(held)
        self.update()

    def mousePressEvent(self, event):
        self.press(self.hit(event.pos().x(), event.pos().y()))

    def mouseReleaseEvent(self, event):
        self.release()

    def hideEvent(self, event):
        self.release()

    def draw(self, w, h):
        cx, cy, r = self.place()
        enabled = self.m.control == "MANUAL"
        area = QtCore.QRectF(cx-r, cy-r, 2*r, 2*r)
        for name, word, angle in self.SIDES:
            self.p.setPen(QtGui.QPen(QtGui.QColor(BG), 5))
            self.p.setBrush(QtGui.QColor("#145ed4" if self.held == name and enabled else "#24456f" if enabled else "#1b2a3f"))
            self.p.drawPie(area, (angle-45)*16, 90*16)
            dx, dy = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[angle]
            x, y = cx+dx*r*.68, cy+dy*r*.68
            color = INK if enabled else GRAY
            top = y-12
            tip = [(dx*13, dy*13), (-dx*7-dy*13, -dy*7-dx*13), (-dx*7+dy*13, -dy*7+dx*13)]
            self.p.setPen(Qt.NoPen)
            self.p.setBrush(QtGui.QColor(color))
            self.p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x+a, top+b) for a, b in tip]))
            self.text(x-40, y+6, 80, 24, word, 15, color, True, Qt.AlignHCenter)
        self.p.setPen(QtGui.QPen(QtGui.QColor(BG), 5))
        self.p.setBrush(QtGui.QColor("#90132b" if self.held == "STOP" else "#c32942"))
        self.p.drawEllipse(QtCore.QPointF(cx, cy), r*.36, r*.36)
        self.text(cx-50, cy-20, 100, 40, "STOP", 19, INK, True, Qt.AlignHCenter)


class Checks(Canvas):
    def draw(self, w, h):
        m = self.m
        live = bool(m.agv and m.connected and m.fresh(m.agv))
        self.box(0, 0, w, h)
        self.text(14, 6, w-28, 24, "수동 조작 조건", 15, GRAY, True)
        rows = (("통신 연결", m.connected), ("AGV 실시간 신호", live), ("AGV 대기 상태", m.ready()),
                ("진행 중인 작업 없음", not m.active), ("MANUAL 선택", m.control == "MANUAL"))
        step = (h-40)/len(rows)
        for i, (name, ok) in enumerate(rows):
            y = 34+i*step
            if ok:
                self.tick(26, y+step/2, 14, GREEN)
            else:
                self.text(16, y, 26, step, "–", 18, GOLD, True)
            self.text(46, y, w-120, step, name, 15)
            self.text(w-74, y, 60, step, "확인" if ok else "대기", 14, GREEN if ok else GOLD, True, Qt.AlignRight)


class Touch:
    def __init__(self, window, layout):
        self.m = window.model
        window.setStyleSheet(STYLE)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(5)
        top = W.QHBoxLayout()
        layout.addLayout(top)
        lines = W.QVBoxLayout()
        lines.setSpacing(2)
        top.addLayout(lines, 1)
        self.header, self.alert = label(), label()
        self.alert.setFixedHeight(21)
        lines.addWidget(self.header, 1)
        lines.addWidget(self.alert)
        self.resume = W.QPushButton("다시 시작")
        self.resume.setObjectName("resume")
        self.resume.clicked.connect(lambda checked=False: self.choose("AUTO"))
        self.resume.hide()
        top.addWidget(self.resume)
        stop = W.QPushButton("STOP")
        stop.setObjectName("stop")
        stop.pressed.connect(self.m.stop)
        top.addWidget(stop)
        tabs = self.tabs = W.QTabWidget()
        tabs.setUsesScrollButtons(False)
        layout.addWidget(tabs, 1)
        self.painted = []

        plant = page(tabs, "공장 관제")
        self.window = window
        self.factory = self.paint(Factory(self.m, self.open))
        plant.addWidget(self.factory, 1)
        plant.addWidget(self.paint(AgvPanel(self.m, 92)))

        self.details, self.samples, self.seen, self.uptime = {}, {}, {}, {}
        self.rows, self.pictures = {}, {}
        for target in TASKS:
            body = page(tabs, "설비 " + target[-1])
            self.details[target] = body.parentWidget()
            self.samples[target] = deque(maxlen=100)
            self.uptime[target] = [0, 0]
            self.pictures[target] = self.paint(Detail(self.m, target, self.samples[target], self.uptime[target]))
            body.addWidget(self.pictures[target], 1)
            row = self.rows[target] = W.QHBoxLayout()
            body.addLayout(row)
            back = W.QPushButton("‹  공장 관제")
            back.clicked.connect(lambda checked=False: tabs.setCurrentIndex(0))
            row.addWidget(back)

        page(tabs, "구역 맵").addWidget(self.paint(Map(self.m)))

        control = page(tabs, "수동 제어")
        row = W.QHBoxLayout()
        control.addLayout(row, 1)
        self.pad = self.paint(Pad(self.m, window))
        row.addWidget(self.pad, 1)
        side = W.QVBoxLayout()
        row.addLayout(side, 1)
        modes = W.QHBoxLayout()
        side.addLayout(modes)
        self.modes = {}
        for name in ("AUTO", "MANUAL"):
            b = self.modes[name] = W.QPushButton(name)
            b.setCheckable(True)
            b.clicked.connect(lambda checked=False, n=name: self.choose(n))
            modes.addWidget(b)
        side.addWidget(self.paint(Checks(self.m, 190)), 1)
        side.addWidget(W.QLabel("누르는 동안만 이동 요청 · 놓으면 정지"))

        records = page(tabs, "작업 이력")
        records.addWidget(self.paint(Kpis(self.m, 48)))
        self.history = W.QTextBrowser()
        self.history.setOpenLinks(False)
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        W.QScroller.grabGesture(self.history.viewport(), W.QScroller.TouchGesture)
        records.addWidget(self.history, 1)
        self.version = None

        detail = page(tabs, "상세 신호")
        row = W.QHBoxLayout()
        detail.addLayout(row, 1)
        window.summary.setObjectName("box")
        window.summary.setStyleSheet("font-size:13px")
        window.summary.setAlignment(Qt.AlignTop)
        window.summary.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
        row.addWidget(window.summary, 3)
        window.events = W.QPlainTextEdit()
        window.events.setReadOnly(True)
        window.events.setStyleSheet("font-size:13px")
        row.addWidget(window.events, 2)
        close = W.QPushButton("관제 종료")
        close.clicked.connect(window.close)
        detail.addWidget(close)

    def paint(self, widget):
        self.painted.append(widget)
        return widget

    def open(self, target):
        self.tabs.setCurrentWidget(self.details[target])

    def choose(self, name):
        self.m.select(name)
        self.mark_mode()

    def mark_mode(self):
        for name, button in self.modes.items():
            button.setChecked(self.m.control == name)

    def collect(self, target, frame):
        """Trend and uptime since the dashboard started. Gaps without live data are not counted."""
        old = self.seen.get(target)
        if not frame or not frame["sensor_valid"] or (old and old[0] == (frame["boot_id"], frame["sequence"])):
            return
        at = datetime.strptime(frame["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        self.seen[target] = ((frame["boot_id"], frame["sequence"]), at, frame["status"])
        if old and 0 < at-old[1] <= self.m.cfg["fresh_sec"]:
            self.uptime[target][0] += (at-old[1])*(old[2] == "NORMAL")
            self.uptime[target][1] += at-old[1]
        value = percent(self.m, target)
        if value is not None:
            self.samples[target].append((at, value))

    def warning(self):
        """Seen from every tab. Returns text and color, or None when nothing needs attention."""
        m = self.m
        if not m.connected:
            return "통신 끊김 · 브로커 연결을 기다리는 중", RED
        if m.control == "HOLD":
            wait = "" if m.ready() else "  ·  AGV 대기 신호 확인 중"
            return "일시 정지  ·  원인: " + korean(m.hold_reason or "확인 필요") + wait, GOLD
        waiting = {t["equipment_id"] for t in m.queue}
        faults = []
        for target in TASKS:
            s = look(m, target)
            if s["live"] and s["fault"]:
                active = m.active and m.active["equipment_id"] == target
                faults.append(f'{target} {s["code"]} ' + ("처리 중" if active else "대기" if target in waiting else "미처리"))
            elif target == "EQ-02" and self.factory.camera and self.factory.camera.card()["fault"]:
                faults.append("EQ-02 E202 카메라 감지")
        return ("고장  ·  " + "  /  ".join(faults), RED) if faults else None

    def trial(self, target, callback):
        """Mock tab only. A real fault must come from the equipment itself."""
        button = W.QPushButton(f"설비 {target[-1]} 모의 고장 발생")
        button.setObjectName("trial")
        button.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        button.clicked.connect(lambda checked=False: callback())
        return button

    def update(self, transport):
        m = self.m
        recorder = getattr(self.window, "recorder", None)
        mode = {"AUTO": "자동", "MANUAL": "수동", "HOLD": "일시 정지"}[m.control]
        self.header.setText(" &nbsp;&nbsp; ".join([
            ink("RE:PAIR", "#ffffff", 19), ink("SIMULATION", GOLD, 13),
            ink("● " + transport + (" 연결" if m.connected else " 끊김"), GREEN if m.connected else RED),
            ink(mode, GOLD if m.control == "HOLD" else BLUE),
            datetime.now().strftime("%H:%M:%S")]
            + ([ink("●", "#ff3b4b", 14) + "&nbsp;" + ink(recorder.clock(), INK, 12)] if recorder and recorder.active else [])))
        if recorder:
            recorder.label()
        self.mark_mode()
        warning = self.warning()
        self.alert.setText(escape(warning[0]) if warning else "")
        self.alert.setStyleSheet(f"background:{warning[1]};color:{BG};border-radius:5px;padding:0 8px;"
                                 "font-size:14px;font-weight:bold" if warning else "")
        self.resume.setVisible(m.control == "HOLD" and m.connected)
        self.resume.setEnabled(bool(m.ready() and not m.active))
        for target in TASKS:
            self.collect(target, m.equipment.get(target))
        rows = m.history()
        if self.version != m.history_version:
            self.version = m.history_version
            entries = []
            for r in rows:
                shade = GREEN if r["state"] == "COMPLETED" else GOLD if not r["ended"] else RED
                took = "—" if r["seconds"] is None else f'{r["seconds"]}초'
                entries.append(
                    f'<tr><td>{ink(WORDS.get(r["state"], r["state"]), shade, 16)}</td>'
                    f'<td>{ink(r["target"], INK)} {r["code"]}<br>{JOBS[r["action"]]}</td>'
                    f'<td>고장 {local(r["detected"])}<br>{ink("ID " + r["task"], GRAY, 12)}</td>'
                    f'<td>시작 {local(r["started"])[-8:]}<br>종료 {local(r["ended"])[-8:]}</td>'
                    f'<td>{ink(took, INK)}<br>{ink(korean(r["reason"] or ""), GRAY, 13)}</td></tr>')
            self.history.setHtml('<table width="100%" cellpadding="6">' + "".join(entries) + "</table>"
                                 if entries else "등록된 작업 없음")
        for widget in self.painted:
            if widget.isVisible():
                widget.update()
