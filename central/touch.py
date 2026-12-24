"""LCD presentation. The scheduler is the sole owner of control and task transitions."""
from collections import deque
from datetime import datetime, timezone
from html import escape
from math import atan2, degrees, hypot
from time import monotonic

from common.constants import TASKS
from central import floor
from central.mock_readings import FIELDS
from central.scheduler import JOINTS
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
    ("ARM_LEFT", "팔 왼쪽"), ("ARM_RIGHT", "팔 오른쪽"), ("ARM_UP", "팔 위"), ("ARM_DOWN", "팔 아래"),
    ("ARM_FORWARD", "팔 앞으로"), ("ARM_BACKWARD", "팔 뒤로"), ("ARM_HOME", "팔 초기 자세"),
    ("GRIP_OPEN", "그리퍼 열기"), ("GRIP_CLOSE", "그리퍼 닫기"),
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
STYLE = """
QWidget {background:#0a1322;color:#eef5ff;font-size:15px;}
QLabel {background:transparent;}
QFrame#box,QPlainTextEdit,QTextBrowser {background:#14233a;border:1px solid #294261;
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
QPushButton#jog:disabled {background:#16263b;color:#9aacc4;}
QPushButton#home {background:#4a3a12;border-color:#ffce66;}
QPushButton#home:disabled {background:#16263b;border-color:#2c4361;color:#9aacc4;}
QPushButton#trial {background:#4a3a12;border-color:#ffce66;}
QPushButton#trial:disabled {background:#16263b;border-color:#2c4361;color:#9aacc4;font-size:13px;}
QPushButton#tile {background:#1c304b;}
QPushButton#tile:pressed {background:#145ed4;border-color:#519aff;}
QPushButton#tile:disabled {background:#111d30;border-color:#22344f;}
QPushButton#record {background:#4a1a26;border-color:#ff737f;}
QScrollBar:vertical {width:22px;}
"""


def korean(text):
    for source, target in PHRASES:
        text = text.replace(source, target)
    return " ".join(WORDS.get(word, word) for word in text.split(" "))


def length(seconds):
    seconds = round(seconds)
    return f"{seconds}초" if seconds < 60 else f"{seconds//60}분 {seconds % 60}초" if seconds < 3600 \
        else f"{seconds//3600}시간 {seconds % 3600//60}분"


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
        word, color, icon = {"STALE": "신호 끊김", "RETAIN": "신호 없음"}.get(source, "신호 없음"), GRAY, "?"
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


def homing(m):
    """The AGV reports a move without a task only on its way back to HOME."""
    a = m.agv or {}
    return bool(m.connected and not m.active and a.get("state") == "NAVIGATING"
                and a.get("task_id") is None and m.fresh(a))


class AgvPanel(Canvas):
    def draw(self, w, h):
        m, a, task = self.m, self.m.agv or {}, self.m.active
        live = bool(a and m.connected and m.fresh(a))
        stage = m.stage if task else a.get("state")
        self.box(0, 0, w, h)
        self.text(14, 6, 76, 26, "AGV-01", 17, INK, True)
        word = WORDS.get(stage, "—") if live else "연결 안 됨"
        back = homing(m)
        if back:
            word = "홈 복귀 중"
        self.text(92, 6, 150, 26, "● " + word, 17, (BLUE if task or back else GREEN) if live else GRAY, True)
        area = a.get("current_area") or "—"
        where = f"위치 {area}"
        if task:
            goal = task["equipment_id"]
            where = (goal + " 도착" if area == goal else where + "   →   " + goal) + "   ·   " + JOBS[TASKS[goal][1]]
        elif back:
            where = "HOME으로 이동" + (" · AGV (모의)" if a["boot_id"].startswith("mock-") else "")
        self.text(236, 6, w-236-(150 if task and m.acked else 292), 26, where, 15)
        rows = m.history()
        last = rows[0] if rows else {}
        if m.control == "HOLD":
            note, color = "일시 정지 · 위의 다시 시작을 누르세요", GOLD
        elif m.wait_idle_until is not None:
            note, color = "복구 확인 · AGV 대기 복귀 중", BLUE
        elif task:
            note = ("" if m.acked else "AGV 응답 대기 · ") + "남은 시간 " + length(max(0, int(m.deadline-m.clock())))
            if m.stage == "VERIFYING" and task["equipment_id"] == "EQ-02" and not m.boot.startswith("mock-"):
                note = "창이 깨끗해질 때까지 기다리는 중"
            color = BLUE
        elif back:
            note, color = "HOME 도착 후 출동" if m.queue else "수리 완료", BLUE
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
                 ("평균 복구", "—" if s["seconds"] is None else length(s["seconds"])),
                 ("대기 작업", f"{len(self.m.queue)}건"))
        size = (w+8)/4
        for i, (name, value) in enumerate(items):
            self.box(i*size, 0, size-8, h)
            self.text(i*size+12, 0, 100, h, name, 14, GRAY)
            self.text(i*size+72, 0, size-88, h, value, 15 if len(value) > 5 else 23, INK, True, Qt.AlignRight)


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
        mock_fault = bool(card and s["live"] and s["fault"] and not card["fault"])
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
        if mock_fault:
            self.text(16, h-60, left-32, 24, "모의 고장 진행 중", 15, GOLD, True, Qt.AlignHCenter)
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
        rate = None if total < 1 else 100*normal/total
        if self.live:
            stats = self.live.log.stats()
            rate = stats["rate"]
        items = (("가동률", "—" if rate is None else f"{rate:.0f}%"), ("오늘 고장", f'{stats["faults"]}회'),
                 ("평균 복구", "—" if stats["seconds"] is None else length(stats["seconds"])))
        size = (w+6)/3
        for i, (name, value) in enumerate(items):
            self.box(x+i*size, y, size-6, h)
            self.text(x+i*size+12, y-(8 if self.live else 0), 70, h, name, 13, GRAY)
            if self.live:
                self.text(x+i*size+12, y+10, 70, h, "카메라 실측", 10, GREEN)
            self.text(x+i*size+72, y, size-90, h, value, 14 if len(value) > 5 else 22, INK, True, Qt.AlignRight)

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
        shown = self.SIGNALS
        if self.target in self.m.cfg.get("external", []):
            self.text(x+w-164, y+4, 150, 22, "실물 ESP32" if s["live"] else "실물 ESP32 · 신호 없음", 12,
                      GREEN if s["live"] else GOLD, True, Qt.AlignRight)
            shown = [row for row in shown if not s["live"] or row[0] in s["data"]]  # Only wired inputs.
        size = (w-20)/max(1, len(shown))
        for i, (key, name, on, off) in enumerate(shown):
            value = s["data"].get(key) if s["live"] else None
            shown = "—" if value is None else on if value else off
            self.box(x+14+i*size, y+28, size-8, h-36, "#1b2f49", "#1b2f49")
            self.text(x+14+i*size, y+31, size-8, 20, name, 13, GRAY, False, Qt.AlignHCenter)
            bad = value is not None and ((key == "trip" and value) or (key in ("safe", "healthy") and not value))
            self.text(x+14+i*size, y+51, size-8, 28, shown, 18, RED if bad else INK, True, Qt.AlignHCenter)

    def evidence(self, x, y, w, h, r, task):
        """Why the task may be called finished. Missing reports stay visible as missing."""
        found = task["proof"] if task else r["proof"]
        rows = [("fault", "고장 감지", "고장 입력 = 감지"), ("reset", "리셋 버튼 눌림", "보드가 직접 보고"),
                ("work", "AGV 작업 종료", "모의 AGV 보고" if found.get("mock_agv") else "AGV 보고"), ("normal", "정상 재확인", "작업 종료 뒤 고장 입력 = 없음")]
        whole = all(found.get(key) for key, _, _ in rows)
        if task:
            word, color = "진행 중", BLUE
        elif r["state"] == "COMPLETED":
            word, color = (f'복구 확인 · {r["seconds"]}초', GREEN) if whole else ("완료 · 일부 확인 안 됨", GOLD)
        else:
            word, color = WORDS.get(r["state"], r["state"]) + " · " + korean(r["reason"] or ""), RED
        self.box(x, y, w, h)
        self.text(x+14, y+4, 200, 22, "검증 근거 · 실물 보드", 14, GRAY, True)
        self.text(x+214, y+4, w-228, 22, word, 14, color, True, Qt.AlignRight)
        step = (h-32)/len(rows)
        for i, (key, name, source) in enumerate(rows):
            top, at = y+28+i*step, found.get(key)
            if at:
                self.tick(x+24, top+step/2, 12, GREEN)
            else:
                self.text(x+14, top, 20, step, "–", 15, GRAY, True, Qt.AlignHCenter)
            self.text(x+44, top, 130, step, name, 14, INK if at else GRAY)
            self.text(x+180, top, 90, step, local(at)[-8:] if at else "대기" if task else "확인 안 됨", 14,
                      INK if at else GRAY, True)
            self.text(x+280, top, w-294, step, source, 13, GRAY)

    def recent(self, x, y, w, h):
        if self.target in self.m.cfg.get("external", []) and h > 110:
            task = self.m.active
            task = task if task and task["equipment_id"] == self.target else None
            last = next((r for r in self.m.history() if r["target"] == self.target
                         and (task or r["ended"]) and r["state"] != "SUPPRESSED"), None)
            if task or last and last["proof"]:
                self.evidence(x, y, w, h, last, task)
                return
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
    """Floor seen from above, to scale and with HOME at the bottom, as in the filming plan."""
    changed = QtCore.Signal(int)
    LEGS = ("#22c08a", "#b18cff", "#8a9bb5")  # To the first machine, to the second, back HOME.

    def __init__(self, model, look):
        super().__init__(model)
        self.look, self.buttons = look, []

    def mouseReleaseEvent(self, event):
        for number, area in enumerate(self.buttons):
            if area.contains(QtCore.QPointF(event.pos())) and number != self.m.scene and self.m.choose_scene(number):
                self.changed.emit(number)
                self.update()

    def spot(self, x, y):
        return QtCore.QPointF(self.left+(self.size[3]-y)*self.k, self.top+(self.size[2]-x)*self.k)

    def area(self, x, y, dx, dy):
        return QtCore.QRectF(self.spot(x+dx, y+dy), self.spot(x, y))

    def name(self, point, text, size=13, color=INK, bold=True):
        self.text(point.x()-60, point.y()-10, 120, 20, text, size, color, bold, Qt.AlignHCenter)

    def block(self, room, text, fill, edge, ink="#ffffff"):
        self.p.setBrush(QtGui.QColor(fill))
        self.p.setPen(QtGui.QPen(QtGui.QColor(edge), 1.5))
        self.p.drawRoundedRect(room, 3, 3)
        self.name(room.center(), text, 13, ink)

    def road(self, points, color):
        """Rounded corners, because the vehicle does not turn on the spot at each of them."""
        points = [self.spot(*point) for point in points]
        path = QtGui.QPainterPath(points[0])
        for a, b in zip(points[1:-1], points[2:]):
            path.quadTo(a, (a+b)/2)
        path.lineTo(points[-1])
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor(color), 2.5, Qt.DashLine, Qt.RoundCap))
        self.p.drawPath(path)

    def ground(self, w, h, goal):
        m, p, s = self.m, self.p, floor.SCENES[self.m.scene]
        x0, y0, x1, y1 = self.size = s["size"]
        self.k = min((h-12)/(x1-x0), (w-12)/(y1-y0))
        self.left, self.top = (w-(y1-y0)*self.k)/2, (h-(x1-x0)*self.k)/2
        p.setBrush(QtGui.QColor("#14233b"))
        p.setPen(QtGui.QPen(QtGui.QColor("#46618a"), 1.5))
        p.drawRect(self.area(x0, y0, x1-x0, y1-y0))
        p.setPen(QtGui.QPen(QtGui.QColor("#223654"), 1))
        for value in range(0, x1, 25):
            p.drawLine(self.spot(value, y0), self.spot(value, y1))
        for value in range(-(-y0//25)*25, y1, 25):
            p.drawLine(self.spot(x0, value), self.spot(x1, value))
        for key in s["goals"] + ((goal,) if goal and goal not in s["goals"] else ()):
            p.setBrush(QtGui.QColor("#1d3a63"))
            p.setPen(QtGui.QPen(QtGui.QColor(BLUE if key == goal else "#40659a"), 1.5))
            p.drawRect(self.area(*floor.lane(m.scene, key)))
        stops = ("HOME",)+s["goals"]+("HOME",) if goal in (None, *s["goals"]) else ("HOME", goal)
        for leg, color in zip(zip(stops, stops[1:]), self.LEGS):
            points = floor.route(m.scene, *leg)
            if points:
                self.road(points, color)
        for number, (x, y) in s["others"].items():
            self.block(self.area(x, y-floor.WIDE/2, floor.DEEP, floor.WIDE), number, "#52627a", "#7d8da6")
        self.block(self.area(-13, -15, 26, 30), "", "#0d1626", "#6985ab")
        self.name(self.spot(-9, 0), "HOME", 10, GRAY)
        for key in s["fronts"]:
            look, body = self.look(key), self.area(*floor.body(m.scene, key))
            self.block(body, key[-1], "#1c5fb8", look["color"])
            self.name(QtCore.QPointF(body.center().x(), body.top()-9), look["word"], 12, look["color"])

    def vehicle(self, x, y, heading, color):
        self.p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 2))
        self.p.setBrush(QtGui.QColor(color))
        self.p.drawPolygon(QtGui.QPolygonF([self.spot(*point) for point in floor.corners(x, y, heading or 0)]))

    def driven(self):
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#5aa9ff"), 3.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        line = []
        for point in list(self.m.trail)+[None]:
            if point is not None:
                line.append(self.spot(*point))
                continue
            if len(line) > 1:
                self.p.drawPolyline(QtGui.QPolygonF(line))
            line = []

    def draw(self, w, h):
        m, p, wide = self.m, self.p, 268
        self.box(0, 0, wide, h, "#0d1829")
        a, task, place = m.agv or {}, m.active, m.position()
        live = bool(a and m.connected and m.fresh(a))
        area, goal = a.get("current_area") if live else None, task["equipment_id"] if task else None
        self.ground(wide, h, goal)
        if place:
            self.driven()
            self.vehicle(place["x"], place["y"], place["heading"], "#1c74e0")
        elif area:
            self.vehicle(*floor.stop(m.scene, area), floor.facing(m.scene, area), "#4a6588")

        x, side, locked = wide+8, w-wide-8, m.moving()
        size = (side+6)/len(floor.SCENES)
        self.buttons = [QtCore.QRectF(x+i*size, 0, size-6, 58) for i in range(len(floor.SCENES))]
        for number, (room, s) in enumerate(zip(self.buttons, floor.SCENES)):
            chosen = number == m.scene
            self.box(room.x(), 0, room.width(), 58, "#145ed4" if chosen else "#16263b" if locked else "#1c304b",
                     "#519aff" if chosen else "#2c4361")
            ink = INK if chosen or not locked else "#6f819b"
            self.text(room.x(), 6, room.width(), 24, f'시나리오 {s["number"]}', 15, ink, True, Qt.AlignHCenter)
            self.text(room.x(), 30, room.width(), 20, s["name"], 12, ink, False, Qt.AlignHCenter)

        half, top = (side-8)/2, 66
        self.box(x, top, half, 176)
        self.text(x+14, top+8, half-28, 22, "AGV 현재 위치", 15, GRAY, True)
        rows = (("앞으로", f'{place["x"]:.0f} cm'), ("왼쪽으로" if place["y"] > 0 else "오른쪽으로", f'{abs(place["y"]):.0f} cm'),
                ("방향", "—" if place["heading"] is None else f'{place["heading"]:.0f}°')) if place else (
                ("앞으로", "—"), ("오른쪽으로", "—"), ("방향", "—"))
        for i, (label, value) in enumerate(rows):
            self.text(x+14, top+36+i*32, 90, 30, label, 14, GRAY)
            self.text(x+100, top+36+i*32, half-114, 30, value, 20, INK, True, Qt.AlignRight)
        source, color = ("모의 좌표", GOLD) if place and place["mock"] else ("AGV가 보낸 좌표", GREEN) if place else (
            "좌표 없음 · 구역만 표시", GOLD) if live else ("AGV 신호 대기", GRAY)
        self.text(x+14, top+142, half-28, 26, source, 14, color, True)

        right = x+half+8
        self.box(right, top, half, 176)
        self.text(right+14, top+8, half-28, 22, "이동 상태", 15, GRAY, True)
        state = "AGV 신호 대기" if not live else WORDS.get(m.stage, m.stage) if task else (
            "홈 복귀 중" if homing(m) else "대기 중")
        self.text(right+14, top+36, half-28, 30, state, 20, BLUE if live and task else INK, True)
        self.text(right+14, top+66, half-28, 24, ("목적지 설비 " + goal[-1] if goal else "목적지 없음") if live else "", 14, GRAY)
        self.text(right+14, top+104, half-28, 20, "이 시나리오의 순서", 12, GRAY)
        order = " → ".join(["설비 " + key[-1] for key in floor.SCENES[m.scene]["goals"]]+["HOME"])
        self.text(right+14, top+124, half-28, 24, order, 13, INK, True)

        low = top+184
        self.box(x, low, side, h-low)
        cursor = x+14
        for color, label in tuple(zip(self.LEGS, ("설비 1로", "설비 2로", "HOME으로"))) + (("#5aa9ff", "지나온 길"),):
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(color))
            p.drawRoundedRect(QtCore.QRectF(cursor, low+17, 16, 8), 2, 2)
            self.text(cursor+22, low+10, 190, 22, label, 13, INK)
            cursor += 112
        self.text(x+14, low+36, side-28, 22, "회색 설비 3, 4는 신호 없는 모형 · 경로는 예상 · 한 칸 25 cm", 13, GRAY)
        self.text(x+14, low+60, side-28, 22, "이동이 끝나야 시나리오를 바꿀 수 있어요" if locked else
                  "설비를 옮기면 AGV의 목적지 좌표도 같이 바꾸세요", 13, GOLD)


class Factory(Canvas):
    """Isometric plant map with the layout chosen on the map page. Machines are drawn larger than they are.

    The AGV is drawn at the position it reported, or at its zone when it sends no position.
    The dashed line is the expected way, not the driven one."""
    UNIT = 15  # Floor cm in one plan unit. Plan x grows to the right of the vehicle, plan y toward HOME.

    def __init__(self, model, open_detail):
        super().__init__(model, 200)
        self.open_detail, self.spots = open_detail, {}
        self.camera = None

    def working(self):
        return bool(self.m.active and self.m.active["equipment_id"] == "EQ-02")

    def cleaned(self):
        """The camera confirms a clean window, but the AGV has not finished its task. Display only."""
        if not self.camera or not self.working():
            return False
        # The last confirmed verdict, as on the lamps: the AGV may pass the window on its way back.
        return self.camera.card()["live"] and self.camera.feed.latest[1].get("last") == "NORMAL"

    def look(self, target):
        """EQ-02 follows its real camera when there is one. A mock fault stays visible and labelled."""
        s = look(self.m, target)
        if target != "EQ-02" or self.camera is None:
            value = percent(self.m, target) if target == "EQ-02" and s["live"] else None
            return dict(s, name=NAMES[target], extra=f"오염 {value:.0f}%" if value is not None
                        else s["code"] if s["live"] and s["fault"] else "")
        card = self.camera.card()
        shown = dict(s, name="검사창 · 카메라", extra="")
        if self.cleaned():
            shown.update(card, word="정상", color=GREEN, icon="✓", fault=False, extra="확인 중")  # The window is clean. Only the task is still open.
        elif s["live"] and s["fault"] and not card["fault"]:
            shown["extra"] = "E202" if self.working() else "모의 E202"
        else:
            shown.update(card)
            if card["value"] is not None:
                shown["extra"] = f'오염 {card["value"]:.1f}%'
            elif card.get("held"):
                shown["extra"] = card["held"] + " 확인"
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

    def block(self, x, y, dx, dy, z, base, color):
        """Visible faces of a box: toward +y, toward +x, and the top."""
        x2, y2, z2 = x+dx, y+dy, base+z
        faces = (((x, y2, base), (x2, y2, base), (x2, y2, z2), (x, y2, z2)),
                 ((x2, y, base), (x2, y2, base), (x2, y2, z2), (x2, y, z2)),
                 ((x, y, z2), (x2, y, z2), (x2, y2, z2), (x, y2, z2)))
        for face, shade in zip(faces, (150, 190, 100)):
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
        """Drawn with its front toward the viewer. A turned one is at its true place, but its real front would be hidden."""
        color = s["color"]
        alarm = s["live"] and s["fault"]
        dx, dy = 1.9, 1.2
        middle, front = self.plan(*floor.SCENES[self.m.scene]["fronts"][target])
        if floor.facing(self.m.scene, target):
            left, low, deep, wide = floor.body(self.m.scene, target)
            middle, front = self.plan(left+deep/2, low+wide/2)
            front += dy/2
        x, y = middle-dx/2, front-dy
        self.glow(self.at(middle, y+dy/2), self.a*2.5, color, (90+110*pulse) if alarm else 70)
        self.block(x, y, dx, dy, .3, 0, "#50688a")
        self.block(x+.1, y+.1, dx-.2, dy-.2, 1.25, .3, "#8ea6c6")
        f = front-.1
        window = target == "EQ-02"
        self.shape(((x+.35, f, .6), (x+dx-.35, f, .6), (x+dx-.35, f, 1.35), (x+.35, f, 1.35)),
                   "#a9e2ff" if window else "#16263f", "#eef7ff" if window else "#c9d8ec", 1.3)
        if not window:  # operator panel with the reset button
            self.p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 1))
            self.p.setBrush(QtGui.QColor("#ff4f5e"))
            self.p.drawEllipse(self.at(middle, f, .98), self.a*.2, self.a*.24)
        elif alarm:
            self.p.setPen(Qt.NoPen)
            self.p.setBrush(QtGui.QColor("#5a4630"))
            for side, z, r in ((-.3, 1.05, .2), (.1, .9, .14), (.35, 1.12, .1)):
                self.p.drawEllipse(self.at(middle+side, f, z), self.a*r, self.a*r)
        lamp = self.at(x+.4, y+.4, 2.15)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#c9d8ec"), 2))
        self.p.drawLine(self.at(x+.4, y+.4, 1.55), lamp)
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

    def plan(self, x, y):
        """Floor cm to plan units, kept on the floor."""
        far, left = floor.SCENES[self.m.scene]["size"][2:]
        return max(.6, min(self.wide-.6, (left-y)/self.UNIT)), max(.6, min(self.long-.6, (far-x)/self.UNIT))

    def stop(self, key):
        return self.plan(*floor.stop(self.m.scene, key))

    def route(self, start, goal):
        way = floor.route(self.m.scene, start, goal)
        if not way:
            return
        points = QtGui.QPolygonF([self.at(*self.plan(*point)) for point in way])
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
        self.text(x+w-84, y+27, 74, 28, s["extra"], 12 if len(s["extra"]) > 7 else 14, INK, True, Qt.AlignRight)
        return QtCore.QRectF(x, y, w, 60)

    def draw(self, w, h):
        m = self.m
        side = 178
        wide = w-side-8
        self.box(0, 0, wide, h, "#0d1829")
        x0, y0, x1, y1 = floor.SCENES[m.scene]["size"]
        self.long, self.wide = (x1-x0)/self.UNIT, (y1-y0)/self.UNIT
        both = self.long+self.wide
        self.b = (h-70)/both
        self.a = min(self.b*2.3, (wide-24)/both)
        self.cx, self.top = wide/2+(self.long-self.wide)/2*self.a, 62
        pulse = abs(m.utc()*1.2 % 2-1)

        self.shape(((0, 0), (self.wide, 0), (self.wide, self.long), (0, self.long)), "#1a2b45", "#46618a", 1.5)
        self.p.setPen(QtGui.QPen(QtGui.QColor("#243956"), 1))
        for i in range(1, int(self.long)+1):
            self.p.drawLine(self.at(0, i), self.at(self.wide, i))
        for i in range(1, int(self.wide)):
            self.p.drawLine(self.at(i, 0), self.at(i, self.long))

        a, task = m.agv or {}, m.active
        live = bool(a and m.connected and m.fresh(a))
        area, goal = a.get("current_area") if live else None, task["equipment_id"] if task else None
        place, scene = m.position(), floor.SCENES[m.scene]
        here = self.plan(place["x"], place["y"]) if place else self.stop(area) if area else None
        for key in ("HOME", *TASKS):
            x, y = self.stop(key)
            chosen = key in (area, goal)
            self.shape(((x-.6, y-.6), (x+.6, y-.6), (x+.6, y+.6), (x-.6, y+.6)),
                       "#1b4f94" if chosen else "#2b3f5e", BLUE if chosen else "#6985ab", 2)
        if here and goal and area != goal:
            self.route(area or "HOME", goal)

        looks = {target: self.look(target) for target in TASKS}
        # The card of the machine that stands farther left goes left, so that the lines never cross.
        order = sorted(TASKS, key=lambda key: self.at(*self.stop(key)).x())
        bodies, items = {}, []
        for number, spot in scene["others"].items():
            items.append((self.plan(*spot), "other", number))
        for target in TASKS:
            items.append((self.plan(*scene["fronts"][target]), "machine", target))
        if here:
            items.append((here, "agv", None))
        for (x, y), kind, name in sorted(items, key=lambda item: sum(item[0])):  # Far ones first.
            if kind == "other":  # A model without any signal: no state, no card.
                self.block(x-.65, y-.9, 1.3, .9, 1.1, 0, "#66758c")
                spot = self.at(x, y-.45, 1.1)
                self.text(spot.x()-45, spot.y()-9, 90, 18, "설비 " + name, 11, "#e3eaf4", True, Qt.AlignHCenter)
            elif kind == "machine":
                bodies[name] = self.machine(name, looks[name], pulse)
            else:
                self.vehicle(x, y)
        for left, target in zip((8, wide-184), order):
            s, body = looks[target], bodies[target]
            end = QtCore.QPointF(body.center().x(), body.top()+4)
            self.p.setPen(QtGui.QPen(QtGui.QColor(s["color"]), 1.5))
            self.p.drawLine(QtCore.QPointF(left+88, 66), end)
            self.spots[target] = (self.callout(left, 8, 176, target, s), body)
        home = self.at(*self.stop("HOME"))
        if here:
            spot = self.at(*here)
            self.text(spot.x()-45, spot.y()+self.b*1.1, 90, 18, "AGV-01", 13, "#ffffff", True, Qt.AlignHCenter)
        if area != "HOME":
            self.text(home.x()-45, home.y()-9, 90, 18, "HOME", 12, INK, True, Qt.AlignHCenter)
        self.text(10, h-21, 170, 16, f'시나리오 {scene["number"]} · 경로는 예상', 11, GRAY)
        if not here:
            self.text(wide-150, h-23, 140, 18, "AGV 홈 복귀 중" if homing(m) else "AGV 구역 사이" if live else "AGV 신호 대기", 12, GOLD, True, Qt.AlignRight)

        stats = m.stats()
        items = (("오늘 완료", f'{stats["done"]}건'), ("성공률", "—" if stats["rate"] is None else f'{stats["rate"]}%'),
                 ("평균 복구", "—" if stats["seconds"] is None else length(stats["seconds"])), ("대기 작업", f"{len(m.queue)}건"))
        tall = (h+6)/4
        for i, (name, value) in enumerate(items):
            self.box(wide+8, i*tall, side, tall-6)
            self.text(wide+20, i*tall, 80, tall-6, name, 13, GRAY)
            self.text(wide+90, i*tall, side-94, tall-6, value, 16 if len(value) > 5 else 24, INK, True, Qt.AlignRight)


class Signals(Canvas):
    """The AGV and the broker. The equipment has its own pages."""
    def draw(self, w, h):
        m, a = self.m, self.m.agv or {}
        age = None
        if a:
            sent = datetime.strptime(a["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            age = max(0, int(m.utc()-sent.timestamp()))
        live = bool(a and m.connected and m.fresh(a))
        kind = robot(self.transport)
        word = "홈 복귀 중" if homing(m) else WORDS.get(a.get("state"), "—")
        shade = GREEN if a.get("state") == "IDLE" else RED if a.get("state") in ("FAILED", "ABORTED") else BLUE
        order = "없음" if not m.active else "수락함" if m.acked else "응답 대기"
        tall = (h-6)/2
        self.card(0, w, tall, "AGV-01" + kind, "", word if live else "신호 없음", shade if live else RED,
                  "" if age is None else f"{length(age)} 전 수신", GREEN if live else RED,
                  (("현재 위치", (a.get("current_area") or "구역 사이") if live else "—"), ("명령", order)))
        mode = {"AUTO": "자동", "MANUAL": "수동", "HOLD": "일시 정지"}[m.control]
        self.card(tall+6, w, tall, "관제 서버", "MQTT 통신", "연결됨" if m.connected else "끊김",
                  GREEN if m.connected else RED, f"끊김 {m.drops}회", GOLD if m.drops else GRAY,
                  (("관제 모드", mode), ("대기 작업", " → ".join(t["equipment_id"] for t in m.queue) or "없음")))

    transport = ""

    def card(self, y, w, h, name, sub, word, color, side, shade, rows):
        self.box(0, y, w, h, edge=RED if color == RED else EDGE)
        self.text(14, y+7, w-120, 26, name, 17, INK, True)
        self.text(w-114, y+7, 100, 26, sub, 13, GRAY, align=Qt.AlignRight)
        self.p.setPen(Qt.NoPen)
        self.p.setBrush(QtGui.QColor(color))
        self.p.drawEllipse(QtCore.QPointF(22, y+51), 7, 7)
        self.text(38, y+36, w-160, 30, word, 21, color, True)
        self.text(w-134, y+36, 120, 30, side, 14, shade, True, Qt.AlignRight)
        self.p.setPen(QtGui.QPen(QtGui.QColor(EDGE), 1))
        self.p.drawLine(14, int(y+72), int(w-14), int(y+72))
        step = (h-80)/len(rows)
        for i, (key, value) in enumerate(rows):
            self.text(14, y+75+i*step, 90, step, key, 15, GRAY)
            self.text(104, y+75+i*step, w-118, step, value, 16, INK, True, Qt.AlignRight)


class Job(Canvas):
    def draw(self, w, h):
        m, task = self.m, self.m.active
        self.box(0, 0, w, h, edge=BLUE if task else EDGE)
        self.text(14, 0, 56, h, "진행 중", 14, GRAY)
        if task:
            text = f'{task["equipment_id"]} {JOBS[TASKS[task["equipment_id"]][1]]}  ·  {WORDS.get(m.stage, m.stage)}'
        else:
            text = "복구 확인  ·  AGV 대기 복귀 중" if m.wait_idle_until is not None else "없음"
        self.text(76, 0, w-(180 if task else 90), h, text, 17, INK if task else GRAY, True)
        if task:
            self.text(w-100, 0, 86, h, task["task_id"][:8], 13, GRAY, align=Qt.AlignRight)


class Tile(W.QPushButton):
    """A touch button with one short note under its name."""
    def __init__(self, name, note):
        super().__init__(name)
        self.note, self.wait = note, ""
        self.setObjectName("tile")
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def block(self, reason):
        self.wait = reason
        self.setEnabled(not reason)
        self.update()

    def paintEvent(self, event):
        option = W.QStyleOptionButton()
        self.initStyleOption(option)
        name, option.text = option.text, ""
        p = W.QStylePainter(self)
        p.drawControl(W.QStyle.CE_PushButton, option)
        h, on = self.height(), self.isEnabled()
        for text, size, bold, y, tall, color in ((name, 19, True, h/2-31, 30, INK if on else "#7f93b0"),
                                                 (self.wait or self.note, 14, False, h/2+3, 24, GRAY)):
            font = QtGui.QFont(self.font())
            font.setPixelSize(size)
            font.setBold(bold)
            p.setFont(font)
            p.setPen(QtGui.QColor(color))
            p.drawText(QtCore.QRect(4, int(y), self.width()-11, tall), int(Qt.AlignCenter), text)


def robot(transport):
    return next((kind for kind in (" (모의)", " (실물)") if "AGV" + kind in transport), "")


def shade(line):
    """Color of a log line, from the original text."""
    if any(word in line for word in ("FAILED", "ABORTED", "disconnected", "timeout", "offline", "failed", "Rejected", "QUEUED", "실패")):
        return RED
    return GREEN if "COMPLETED" in line else BLUE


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


class ArmPad(Pad):
    SIDES = (("ARM_RIGHT", "오른쪽", 0), ("ARM_UP", "위", 90), ("ARM_LEFT", "왼쪽", 180), ("ARM_DOWN", "아래", 270))


class Angles(Canvas):
    NAMES = ("좌우 회전", "위아래", "앞뒤", "그리퍼")

    def draw(self, w, h):
        self.box(0, 0, w, h)
        self.text(14, 4, 150, 24, "관절 각도", 15, GRAY, True)
        self.text(w-190, 4, 80, 24, "지금", 13, GRAY, True, Qt.AlignRight)
        self.text(w-94, 4, 80, 24, "초기값", 13, GRAY, True, Qt.AlignRight)
        now, step = self.m.angles(), (h-32)/4
        for i, (joint, name) in enumerate(zip(JOINTS, self.NAMES)):
            y = 28+i*step
            self.text(14, y, 80, step, name, 15, INK, True)
            self.text(92, y, 50, step, f"{i+1}번", 12, GRAY)
            value = "—" if now is None else f"{round(now[joint]):+d}°" if round(now[joint]) else "0°"
            self.text(w-190, y, 80, step, value, 18, BLUE, True, Qt.AlignRight)
            self.text(w-94, y, 80, step, "0°", 16, INK, False, Qt.AlignRight)


class Jog(W.QPushButton):
    """Moves while held. Leaving the page while holding also stops."""

    def __init__(self, window, text, command):
        super().__init__(text)
        self.setObjectName("jog")
        self.window_, self.command = window, command
        self.pressed.connect(lambda: window.press_move(command))
        self.released.connect(lambda: window.release_move(command))

    def hideEvent(self, event):
        self.window_.release_move(self.command)
        super().hideEvent(event)


class Checks(Canvas):
    def draw(self, w, h):
        m = self.m
        live = bool(m.agv and m.connected and m.fresh(m.agv))
        self.box(0, 0, w, h)
        self.text(14, 6, w-28, 24, "수동 조작 조건", 15, GRAY, True)
        rows = (("통신 연결", m.connected), ("AGV 실시간 신호", live), ("AGV 대기 상태", m.ready()),
                ("진행 중인 작업 없음", not m.active), ("수동 선택", m.control == "MANUAL"))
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

        self.map = self.paint(Map(self.m, self.factory.look))
        page(tabs, "구역 맵").addWidget(self.map)

        control = page(tabs, "수동 제어")
        modes = W.QHBoxLayout()
        control.addLayout(modes)
        self.parts = W.QStackedWidget()
        control.addWidget(self.parts, 1)
        self.picks = []
        for i, name in enumerate(("AGV 이동", "로봇팔")):
            b = W.QPushButton(name)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda checked=False, n=i: self.pick(n))
            self.picks.append(b)
            modes.addWidget(b, 1)
        modes.addSpacing(10)
        self.pad, side = self.half(Pad(self.m, window))
        self.modes = {}
        for name in ("AUTO", "MANUAL"):
            b = self.modes[name] = W.QPushButton({"AUTO": "자동", "MANUAL": "수동"}[name])
            b.setCheckable(True)
            b.clicked.connect(lambda checked=False, n=name: self.choose(n))
            modes.addWidget(b, 1)
        side.addWidget(self.paint(Checks(self.m, 190)), 1)
        side.addWidget(W.QLabel("누르는 동안만 이동 요청 · 놓으면 정지"))
        self.arm_pad, side = self.half(ArmPad(self.m, window))
        side.addWidget(self.paint(Angles(self.m, 110)), 1)
        grid = W.QGridLayout()
        grid.setSpacing(6)
        side.addLayout(grid)
        self.jogs = [Jog(window, *pair) for pair in (("앞으로", "ARM_FORWARD"), ("뒤로", "ARM_BACKWARD"),
                                                     ("그리퍼 열기", "GRIP_OPEN"), ("그리퍼 닫기", "GRIP_CLOSE"))]
        for i, button in enumerate(self.jogs):
            grid.addWidget(button, *divmod(i, 2))
        self.arm_home = W.QPushButton("초기 자세로  (모두 0°)")
        self.arm_home.setObjectName("home")
        self.arm_home.clicked.connect(lambda checked=False: self.home_arm(window))
        side.addWidget(self.arm_home)

        records = page(tabs, "작업 이력")
        row = W.QHBoxLayout()
        records.addLayout(row)
        row.addWidget(self.paint(Kpis(self.m, 48)), 1)
        self.restart = W.QPushButton("평균 초기화")
        self.restart.clicked.connect(lambda checked=False: self.restart_average(window))
        row.addWidget(self.restart)
        self.history = W.QTextBrowser()
        self.history.setOpenLinks(False)
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        W.QScroller.grabGesture(self.history.viewport(), W.QScroller.TouchGesture)
        records.addWidget(self.history, 1)
        self.version = None

        self.signal_page = W.QWidget()
        tabs.addTab(self.signal_page, "상세 신호")
        row = W.QHBoxLayout(self.signal_page)
        row.setContentsMargins(0, 6, 0, 0)
        row.setSpacing(8)
        left, right = W.QVBoxLayout(), W.QVBoxLayout()
        for side, stretch in ((left, 3), (right, 5)):
            side.setSpacing(6)
            row.addLayout(side, stretch)
        self.signals = self.paint(Signals(self.m, 240))
        left.addWidget(self.signals, 1)
        close = W.QPushButton("관제 종료")
        close.clicked.connect(lambda checked=False: self.leave(window))
        left.addWidget(close)
        right.addWidget(self.paint(Job(self.m, 48)))
        window.events = W.QTextBrowser()
        window.events.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        W.QScroller.grabGesture(window.events.viewport(), W.QScroller.TouchGesture)
        frame = W.QFrame()
        frame.setObjectName("box")
        inside = W.QVBoxLayout(frame)
        inside.setContentsMargins(8, 6, 4, 4)
        inside.setSpacing(2)
        title = W.QLabel(ink("실시간 기록", INK, 16) + "&nbsp;&nbsp;" + ink("최신이 위", GRAY, 13))
        inside.addWidget(title)
        window.events.setStyleSheet("QTextBrowser {border:0;background:transparent;}"
            "QScrollBar:vertical {width:8px;border:0;background:transparent;}"
            "QScrollBar::handle:vertical {background:#3a5678;border-radius:4px;min-height:30px;}"
            "QScrollBar::add-line,QScrollBar::sub-line {height:0;}")
        inside.addWidget(window.events, 1)
        right.addWidget(frame, 1)
        self.logged = None
        self.hint = None  # The mock page puts a ready line here while nothing needs attention.

    def show_log(self):
        lines = tuple(self.m.log)
        if lines == self.logged:
            return
        self.logged = lines
        rows = []
        for line in reversed(lines):
            text, color = line[9:], shade(line)
            if text.endswith(" QUEUED"):
                target = text.split(" ")[0]
                text = f"{target} 고장 {TASKS[target][0]} 접수"
            rows.append(f'<tr><td width="4" bgcolor="{color}"></td><td width="78">{ink(line[:8], GRAY, 14)}</td>'
                        f'<td>{ink(korean(text), INK if color == BLUE else color, 15)}</td></tr>')
        bar = self.window.events.verticalScrollBar()
        place = bar.value()
        self.window.events.setHtml('<table width="100%" cellpadding="4" cellspacing="2">' + "".join(rows) + "</table>")
        bar.setValue(place)

    def half(self, pad):
        """One page of manual control: the pad on the left, the rest on the right."""
        body = W.QWidget()
        self.parts.addWidget(body)
        row, side = W.QHBoxLayout(body), W.QVBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(6)
        row.addWidget(self.paint(pad), 1)
        row.addLayout(side, 1)
        return pad, side

    def pick(self, number):
        self.parts.setCurrentIndex(number)
        for i, button in enumerate(self.picks):
            button.setChecked(i == number)

    def home_arm(self, window):
        """Every joint moves at once, so ask first."""
        if self.sure(window, "팔을 초기 자세로 움직일까요?\n\n1~4번 관절이 모두 0°로 움직입니다.\n팔 주변을 비워 주세요.", "움직이기"):
            self.m.move("ARM_HOME")

    def leave(self, window):
        """Nothing restarts the dashboard after a normal exit, so one stray tap must not end it."""
        if self.sure(window):
            window.close()

    def restart_average(self, window):
        if self.sure(window, "평균 복구 시간을 초기화할까요?\n\n작업 이력과 사진은 그대로 남습니다.", "초기화"):
            self.m.restart_average()
            if self.factory.camera:
                self.factory.camera.log.restart_average()
            window.refresh()

    @staticmethod
    def sure(window, text="관제를 종료할까요?\n\n다시 켜려면 Pi를 재부팅해야 합니다.", word="종료"):
        box = W.QMessageBox(window)
        box.setText(text)
        yes = box.addButton(word, W.QMessageBox.AcceptRole)
        no = box.addButton("취소", W.QMessageBox.RejectRole)
        box.setDefaultButton(no)
        (box.exec if hasattr(box, "exec") else box.exec_)()
        return box.clickedButton() is yes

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
        for button in self.jogs + [self.arm_home]:
            button.setEnabled(self.m.control == "MANUAL")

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
        cleaned = self.factory.cleaned()
        for target in TASKS:
            s = look(m, target)
            if target == "EQ-02" and cleaned:
                continue
            if s["live"] and s["fault"]:
                active = m.active and m.active["equipment_id"] == target
                faults.append(f'{target} {s["code"]} ' + ("처리 중" if active else "대기" if target in waiting else "미처리"))
            elif target == "EQ-02" and self.factory.camera and self.factory.camera.card()["fault"]:
                faults.append("EQ-02 E202 카메라 감지")
        if faults:
            return "고장  ·  " + "  /  ".join(faults), RED
        if cleaned:
            return "설비 2 창 깨끗함  ·  AGV가 작업을 마치면 완료", GREEN
        silent = ["설비 " + target[-1] for target in m.cfg.get("external", ()) if m.sensor_source(target) != "LIVE"]
        return (", ".join(silent) + " 신호 없음  ·  보드 전원과 Wi-Fi를 확인하세요", GOLD) if silent else None

    @staticmethod
    def camera_row(r):
        from central.camera_log import STATES
        word, shade = STATES[r["state"]]
        if r["state"] == "CHECKED":
            seen = f'<a href="{r["id"]}" style="color:{BLUE}">사진 보기</a>' if r["photos"] else "&nbsp;"
            return (f'<tr><td>{ink(word, shade, 16)}</td><td>{ink("EQ-02", INK)}<br>카메라 판정 불가</td>'
                    f'<td>확인 {local(r["began"])}<br>이상 없음</td><td>{seen}</td><td>&nbsp;</td></tr>')
        photo = f'<a href="{r["id"]}" style="color:{BLUE}">사진 보기</a>' if r["photos"] else "&nbsp;"
        return (f'<tr><td>{ink(word, shade, 16)}</td><td>{ink("EQ-02", INK)} E202<br>{ink("카메라 실측", GREEN, 13)}</td>'
                f'<td>고장 {local(r["began"])}<br>최고 오염 {r["peak"]:.1f}%</td>'
                f'<td>{"진행 중" if r["state"] == "OPEN" else ("복구 " if r["state"] == "RECOVERED" else "종료 ") + local(r["ended"])[-8:]}<br>{photo}</td>'
                f'<td>{ink("—" if r["seconds"] is None or r["state"] == "LOST" else length(r["seconds"]), INK)}</td></tr>')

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
            ink("● " + transport + (" 끊김" if not m.connected else "" if " · " in transport else " 연결"), GREEN if m.connected else RED),
            ink(mode, GOLD if m.control == "HOLD" else BLUE),
            datetime.now().strftime("%H:%M:%S")]
            + ([ink("●", "#ff3b4b", 14) + "&nbsp;" + ink(recorder.clock(), INK, 12)] if recorder and recorder.active else [])))
        self.signals.transport = transport
        self.show_log()
        if recorder:
            recorder.label()
        self.mark_mode()
        warning = self.warning()
        hint = self.hint() if self.hint and not warning else ""
        self.alert.setText(escape(warning[0] if warning else hint))
        self.alert.setStyleSheet("background:#15304a;color:#a9d3ff;border-radius:5px;padding:0 8px;font-size:14px;"
                                 "font-weight:bold" if hint else f"background:{warning[1]};color:{BG};border-radius:5px;padding:0 8px;"
                                 "font-size:14px;font-weight:bold" if warning else "")
        self.resume.setVisible(m.control == "HOLD" and m.connected)
        self.resume.setEnabled(bool(m.ready() and not m.active))
        for target in TASKS:
            self.collect(target, m.equipment.get(target))
        rows = m.history()
        camera = self.factory.camera
        version = m.history_version, camera.log.version if camera else None
        if self.version != version:
            self.version = version
            entries = []
            for r in rows:
                shade = GREEN if r["state"] == "COMPLETED" else GOLD if not r["ended"] else RED
                took = "—" if r["seconds"] is None else f'{r["seconds"]}초'
                why = korean(r["reason"] or "")
                if r["state"] == "COMPLETED" and r["target"] in m.cfg.get("external", []) and r["proof"].get("normal"):
                    why = "보드 정상 확인 " + local(r["proof"]["normal"])[-8:]
                entries.append((r["detected"] or "",
                    f'<tr><td>{ink(WORDS.get(r["state"], r["state"]), shade, 16)}</td>'
                    f'<td>{ink(r["target"], INK)} {r["code"]}<br>{JOBS[r["action"]]}</td>'
                    f'<td>고장 {local(r["detected"])}<br>{ink("ID " + r["task"], GRAY, 12)}</td>'
                    f'<td>시작 {local(r["started"])[-8:]}<br>종료 {local(r["ended"])[-8:]}</td>'
                    f'<td>{ink(took, INK)}<br>{ink(why, GRAY, 13)}</td></tr>'))
            if camera:
                entries += [(r["began"], self.camera_row(r)) for r in camera.log.rows()]
                entries.sort(key=lambda entry: entry[0], reverse=True)
            bar = self.history.verticalScrollBar()
            place = bar.value()
            self.history.setHtml('<table width="100%" cellpadding="6">' + "".join(row for _, row in entries) + "</table>"
                                 if entries else "등록된 작업 없음")
            bar.setValue(place)
        for widget in self.painted:
            if widget.isVisible():
                widget.update()
