"""Touch settings for the EQ-02 camera. The camera Pi owns, checks and saves every value."""
from central.camera import ANSWERS, reading
from central.dashboard import QtCore, QtGui, QtWidgets as W
from central.touch import BG, BLUE, BOX, GOLD, GRAY, GREEN, INK, RED, Canvas
import time

Qt = QtCore.Qt
FULL = (1280, 720)
SMALLEST = 120
SENSITIVITY = {level: 60-5*level for level in range(1, 10)}  # 5 is the detector default, drop 35.


class Page(Canvas):
    def __init__(self, model, feed, leave):
        super().__init__(model)
        self.feed, self.leave = feed, leave
        self.mode = "list"  # list, area, confirm
        self.zones, self.pressed = [], None
        self.busy, self.notice = False, None
        self.corner = self.chosen = None
        self.picture = QtCore.QRectF()
        feed.ready.connect(self.refresh)
        feed.answered.connect(self.answered)
        feed.old_reference.connect(self.refresh)

    @QtCore.Slot()
    def refresh(self):
        if self.isVisible():
            self.update()

    def setup(self):
        """Current settings, or None unless the picture is live."""
        current = self.feed.latest
        if current is None or not reading(current, time.monotonic())["live"]:
            return None
        return current[1].get("setup")

    # Actions
    def ask(self, action, value=None):
        if not self.busy:
            self.busy, self.notice = True, ("적용 중", GRAY)
            self.feed.ask(action, value)
            self.update()

    @QtCore.Slot(str, str)
    def answered(self, action, answer):
        self.busy = False
        good = {"reference": "새 기준 사진을 저장했습니다", "save": "설비2 Pi에 저장했습니다"}.get(action, "적용했습니다")
        self.notice = (good, GREEN) if answer == "OK" else (ANSWERS.get(answer, "적용 실패"), RED)
        self.update()

    def show_mode(self, mode):
        self.mode, self.corner, self.chosen, self.notice = mode, None, None, None
        if mode == "confirm":
            self.feed.fetch_reference()
        self.update()

    def back(self):
        self.show_mode("list")
        self.leave()

    # Touch
    def mousePressEvent(self, event):
        at = QtCore.QPointF(event.pos())
        self.pressed = next((i for i, (area, _) in enumerate(self.zones) if area.contains(at)), None)
        if self.pressed is None and self.mode == "area" and self.picture.contains(at):
            self.corner = at
        self.update()

    def mouseMoveEvent(self, event):
        if self.corner is not None:
            self.choose_area(QtCore.QPointF(event.pos()))

    def mouseReleaseEvent(self, event):
        at, index = QtCore.QPointF(event.pos()), self.pressed
        self.pressed = None
        if self.corner is not None:
            self.choose_area(at)
            self.corner = None
        elif index is not None and index < len(self.zones) and self.zones[index][0].contains(at):
            self.zones[index][1]()
        self.update()

    def choose_area(self, at):
        p = self.picture
        clamp = lambda v, low, high: max(low, min(high, v))
        xs = sorted(round((clamp(q.x(), p.left(), p.right())-p.left())/p.width()*FULL[0]) for q in (self.corner, at))
        ys = sorted(round((clamp(q.y(), p.top(), p.bottom())-p.top())/p.height()*FULL[1]) for q in (self.corner, at))
        self.chosen = [xs[0], ys[0], xs[1]-xs[0], ys[1]-ys[0]]
        self.update()

    # Painting
    def button(self, x, y, w, h, text, action, on=False, enabled=True, size=15):
        index = len(self.zones)
        if enabled:
            self.zones.append((QtCore.QRectF(x, y, w, h), action))
        down = enabled and self.pressed == index
        self.box(x, y, w, h, "#145ed4" if on or down else "#1c304b", "#519aff" if on or down else "#2c4361")
        self.text(x, y, w, h, text, size, INK if enabled else "#5d6f88", True, Qt.AlignHCenter)

    def image(self, area, image):
        self.p.fillRect(area, QtGui.QColor("#0d192b"))
        if image is not None:
            self.p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            self.p.drawImage(area, image)

    def draw(self, w, h):
        self.zones = []
        self.p.fillRect(self.rect(), QtGui.QColor(BG))
        setup = self.setup()
        if self.mode != "list" and not setup:
            self.mode, self.notice = "list", ("카메라 연결이 끊겨 취소했습니다", RED)
        if self.mode == "area":
            self.draw_area(w, h)
        else:
            self.draw_list(w, h, setup)
            if self.mode == "confirm":
                self.zones = []
                self.draw_confirm(w, h, setup)

    def draw_list(self, w, h, setup):
        self.button(0, 0, 104, 44, "‹  설비 2", self.back)
        self.text(118, 0, 200, 44, "카메라 설정", 20, INK, True)
        note, color = self.notice or ("바꾸면 바로 적용되고 저장됩니다", GRAY)
        if not setup:
            old = self.feed.latest and reading(self.feed.latest, time.monotonic())["live"]
            note, color = ("설비2 카메라 프로그램을 새 버전으로 바꿔 주세요" if old else "카메라가 연결되면 설정할 수 있습니다"), GOLD
        self.text(w-440, 0, 440, 44, note, 14, color, bool(self.notice) or not setup, Qt.AlignRight)
        self.draw_live(0, 52, 318, h-52, setup)

        s = setup or {}
        ready = bool(setup) and not self.busy
        level = round((60-s.get("drop", 35))/5)
        method, hold = s.get("method"), s.get("hold")
        rows = (("깨끗한 기준 사진", "창을 닦고 손과 AGV를 치운 뒤 찍기"), ("검사 영역", "영상에서 얼룩을 찾을 범위를 끌어서 지정"),
                ("얼룩 민감도", "+를 누를수록 연한 얼룩도 찾음 · 보통 5"), ("위치 자동 보정", "카메라가 조금 밀려도 맞춤 · 평소 켬"),
                ("판정 잠시 멈춤", "손이나 도구로 작업할 때 사용"), ("현재 화면 저장", "원본과 판정 결과를 설비2 Pi에 저장"))
        x, step = 326, (h-52+5)/6
        wide, tall = w-x, step-5
        for i, (name, help_text) in enumerate(rows):
            y = 52+i*step
            self.box(x, y, wide, tall)
            self.text(x+12, y+4, 150, 24, name, 16, INK, True)
            self.text(x+12, y+28, wide-160, 20, help_text, 13, GRAY)
            left, top, high = w-130, y+(tall-44)/2, 44
            if i == 0:
                saved = s.get("reference")
                self.text(x+158, y+5, 150, 22, ("저장 " + saved) if saved else "저장된 사진 없음" if setup else "",
                          12, GREEN if saved else GOLD)
                self.button(left, top, 122, high, "다시 찍기" if saved else "사진 찍기",
                            lambda: self.show_mode("confirm"), enabled=ready and not hold)
            elif i == 1:
                self.button(left, top, 122, high, "영역 바꾸기", lambda: self.show_mode("area"), enabled=ready)
            elif i == 2:
                lower, higher = max(1, min(9, level-1)), max(1, min(9, level+1))
                self.button(left-22, top, 44, high, "–", lambda: self.ask("drop", SENSITIVITY[lower]),
                            enabled=ready and level > 1, size=22)
                self.text(left+22, top, 56, high, level if setup else "—", 18, INK, True, Qt.AlignHCenter)
                self.button(left+78, top, 44, high, "+", lambda: self.ask("drop", SENSITIVITY[higher]),
                            enabled=ready and level < 9, size=22)
            elif i in (3, 4):
                action = "method" if i == 3 else "hold"
                for j, (word, value) in enumerate((("켬", "aligned" if i == 3 else True), ("끔", "direct" if i == 3 else False))):
                    chosen = bool(setup) and (method if i == 3 else hold) == value
                    self.button(left+61*j, top, 61, high, word,
                                lambda a=action, v=value: self.ask(a, v), chosen, ready)
            else:
                self.button(left, top, 122, high, "저장", lambda: self.ask("save"), enabled=ready)

    def draw_live(self, x, y, w, h, setup):
        self.box(x, y, w, h)
        current, now = self.feed.latest, time.monotonic()
        card = reading(current, now)
        self.text(x+12, y+4, 120, 22, "실제 카메라", 14, INK, True)
        state = f'{(now-current[2])*1000:.0f} ms · {current[1].get("fps") or 0:.0f} FPS' if card["live"] else "실시간 아님"
        self.text(x+w-162, y+4, 150, 22, state, 12, GREEN if card["live"] else GOLD, False, Qt.AlignRight)
        area = QtCore.QRectF(x+8, y+30, w-16, (w-16)*9/16)
        self.image(area, current[0] if current else None)
        if not card["live"]:
            self.p.fillRect(area, QtGui.QColor(10, 19, 34, 200))
        top = area.bottom()+6
        self.text(x+12, top, w-110, 34, card["word"] + ("  E202" if card["fault"] else ""), 22, card["color"], True)
        self.text(x+w-102, top, 90, 34, "—" if card["value"] is None else f'{card["value"]:.1f}%', 24, INK, True, Qt.AlignRight)
        top += 38
        self.box(x+8, top, w-16, y+h-top-8, "#0d192b")
        limits = "고장 {:g}% 이상 · 정상 {:g}% 이하".format(setup["fault"], setup["recover"]) if setup else "판정 기준 확인 전"
        lines = ((None, card["note"]), ("#dcc83c", "노란 테두리: 검사하는 영역"), (RED, "빨간색: 얼룩으로 판단한 곳"), (GRAY, limits))
        gap = (y+h-top-14)/4
        for i, (color, text) in enumerate(lines):
            at = top+3+i*gap
            if color:
                self.p.setPen(Qt.NoPen)
                self.p.setBrush(QtGui.QColor(color))
                self.p.drawEllipse(QtCore.QPointF(x+24, at+gap/2), 4, 4)
            self.text(x+(36 if color else 20), at, w-60, gap, text, 13, GRAY if color else INK, not color)

    def draw_area(self, w, h):
        self.text(0, 0, w, 40, "검사할 영역을 손가락으로 끌어 주세요", 20, INK, True)
        tall = min(h-46, (w-150)*9/16)
        self.picture = QtCore.QRectF(0, 46, tall*16/9, tall)
        self.image(self.picture, self.feed.latest[0])
        x, wide = self.picture.right()+12, w-self.picture.right()-12
        ok = False
        if self.chosen:
            k = self.picture.width()/FULL[0]
            a, b, c, d = self.chosen
            ok = c >= SMALLEST and d >= SMALLEST
            self.p.setBrush(QtGui.QColor(101, 181, 255, 50))
            self.p.setPen(QtGui.QPen(QtGui.QColor(BLUE if ok else RED), 3))
            self.p.drawRect(QtCore.QRectF(self.picture.left()+a*k, self.picture.top()+b*k, c*k, d*k))
        for i, text in enumerate(("노란색", "지금 영역", "", "파란색", "새 영역")):
            self.text(x, 50+i*22, wide, 22, text, 14, ("#dcc83c", GRAY, GRAY, BLUE, GRAY)[i], i in (0, 3))
        if self.chosen and not ok:
            self.text(x, 170, wide, 22, "너무 작아요", 14, RED, True)
        self.button(x, h-122, wide, 56, "적용", self.apply_area, on=ok, enabled=ok and self.corner is None, size=17)
        self.button(x, h-58, wide, 56, "취소", lambda: self.show_mode("list"), size=17)

    def apply_area(self):
        area = self.chosen
        self.show_mode("list")
        self.ask("roi", area)

    def draw_confirm(self, w, h, setup):
        self.p.fillRect(self.rect(), QtGui.QColor(4, 9, 18, 205))
        x, y = (w-500)/2, (h-346)/2
        self.box(x, y, 500, 346, BOX, "#519aff", 2)
        self.text(x+20, y+10, 460, 34, "기준 사진을 새로 찍을까요?", 20, INK, True)
        pictures = ((self.feed.reference, "지금 기준 · " + (setup.get("reference") or "없음")),
                    (self.feed.latest[0], "새로 찍힐 화면"))
        for i, (image, text) in enumerate(pictures):
            self.image(QtCore.QRectF(x+20+i*234, y+50, 226, 127), image)
            self.text(x+20+i*234, y+178, 226, 22, text, 13, GRAY, False, Qt.AlignHCenter)
        self.text(x+20, y+206, 460, 24, "• 창이 깨끗한가요?    • 손과 AGV가 안 보이나요?", 15, GOLD, True)
        self.text(x+20, y+232, 460, 22, '새 사진이 앞으로 "정상"의 기준이 됩니다.', 14, GRAY)
        self.button(x+20, y+270, 220, 60, "취소", lambda: self.show_mode("list"), size=17)
        self.button(x+260, y+270, 220, 60, "새 기준으로 저장", self.take_reference, True, size=17)

    def take_reference(self):
        self.show_mode("list")
        self.ask("reference")


def add_page(window, layout, name, build):
    """The page replaces the tabs only, so the header and STOP stay on screen."""
    tabs = window.touch.tabs

    def leave():
        page.hide()
        tabs.show()

    def enter():
        tabs.hide()
        page.show()

    page = build(leave)
    page.hide()
    layout.addWidget(page, 1)
    window.touch.painted.append(page)
    button = W.QPushButton(name)
    button.clicked.connect(lambda checked=False: enter())
    window.touch.rows["EQ-02"].insertWidget(1, button)
    return page, button


def attach(window, feed, layout):
    page, button = add_page(window, layout, "카메라 설정", lambda leave: Page(window.model, feed, leave))
    button.clicked.connect(lambda checked=False: page.show_mode("list"))
    return page, button
