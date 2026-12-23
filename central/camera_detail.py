"""The camera Pi's four analysis pictures on the LCD. Fetched only while this page is open."""
import time

from central.camera import REASONS, reading, verdict
from central.dashboard import QtCore, QtGui
from central.touch import BG, BLUE, GOLD, GRAY, GREEN, INK, Canvas

Qt = QtCore.Qt
TILES = (("원본 영상", "카메라가 보는 그대로", "노란 선: 검사 영역"), ("검사 영역", "얼룩을 찾는 부분만", "잘라서 확대"),
         ("얼룩만 추출", "흰색이 얼룩으로", "판단한 곳"), ("겹쳐 보기", "빨간색이 얼룩", "초록색은 깨끗한 곳"))


class Page(Canvas):
    def __init__(self, model, feed, main, leave):
        super().__init__(model)
        self.feed, self.main, self.leave = feed, main, leave
        self.large, self.zones, self.back_area = None, [], QtCore.QRectF()
        feed.ready.connect(self.refresh)

    @QtCore.Slot()
    def refresh(self):
        self.feed.waiting = False
        if self.isVisible():
            self.update()

    def showEvent(self, event):
        self.large = None
        self.feed.latest = None
        self.feed.wanted.set()

    def hideEvent(self, event):
        self.feed.wanted.clear()

    def mouseReleaseEvent(self, event):
        at = QtCore.QPointF(event.pos())
        if self.back_area.contains(at):
            self.leave()
        elif self.large is not None:
            self.large = None
        else:
            self.large = next((i for i, area in enumerate(self.zones) if area.contains(at)), None)
        self.update()

    def draw(self, w, h):
        self.p.fillRect(self.rect(), QtGui.QColor(BG))
        current, now = self.feed.latest, time.monotonic()
        live = reading(current, now)["live"]
        self.back_area = QtCore.QRectF(0, 0, 104, 44)
        self.box(0, 0, 104, 44, "#1c304b", "#2c4361")
        self.text(0, 0, 104, 44, "‹  설비 2", 15, INK, True, Qt.AlignHCenter)
        self.text(118, 0, 240, 44, "카메라 상세 분석", 20, INK, True)
        state = f'{(now-current[2])*1000:.0f} ms · {current[1].get("fps") or 0:.0f} FPS' if live else "실시간 아님"
        self.text(w-170, 0, 170, 44, state, 14, GREEN if live else GOLD, True, Qt.AlignRight)
        if not current:
            old = not self.feed.linked and reading(self.main.latest, now)["live"]
            self.text(0, 52, w, h-110, "설비2 카메라 프로그램을 새 버전으로 바꿔 주세요" if old else "카메라 연결 중",
                      16, GOLD, True, Qt.AlignHCenter)
            return
        image, info, _ = current
        top, tall = 50, h-50-60
        cells = [QtCore.QRectF((i % 2)*(w+6)/2, top+(i//2)*(tall+6)/2, (w-6)/2, (tall-6)/2) for i in range(4)]
        self.zones = cells
        if self.large is None:
            for i, cell in enumerate(cells):
                self.tile(i, cell, image, info, live)
        else:
            self.tile(self.large, QtCore.QRectF(0, top, w, tall), image, info, live)
        self.footer(info, live, w, h)

    def tile(self, index, cell, image, info, live):
        self.box(cell.x(), cell.y(), cell.width(), cell.height())
        name, *lines = TILES[index]
        x, y = cell.x()+10, cell.y()+6
        self.text(x, y, 118, 22, f"{index+1}  {name}", 14, INK, True)
        for i, line in enumerate(lines):
            self.text(x, y+26+i*17, 118, 17, line, 11, GRAY)
        if index >= 2 and not info.get("measured"):
            self.text(x, y+68, 118, 18, "감시 중", 12, BLUE, True)
        source = QtCore.QRectF(*info["tiles"][index])
        room = cell.adjusted(132, 5, -6, -5)
        size = source.size().scaled(room.size(), Qt.KeepAspectRatio)
        area = QtCore.QRectF(room.center().x()-size.width()/2, room.center().y()-size.height()/2, size.width(), size.height())
        self.p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        self.p.drawImage(area, image, source)
        if not live:
            self.p.fillRect(area, QtGui.QColor(10, 19, 34, 200))
            self.text(area.x(), area.center().y()-12, area.width(), 24, "새 영상 없음", 14, GOLD, True, Qt.AlignHCenter)

    def footer(self, info, live, w, h):
        y = h-54
        self.box(0, y, w, 54)
        text, color = verdict(info) if live else ("카메라 끊김", GRAY)
        pct = info.get("pct") if info.get("pct") is not None else info.get("live_pct")
        self.text(12, y+3, w-330, 26, text, 17, color, True)
        self.text(w-310, y+3, 298, 26, ("오염 —" if pct is None or not live else f"오염 {pct:.2f}%")
                  + f'   연속 {info.get("count")}/{info.get("confirm")}', 16, INK, True, Qt.AlignRight)
        s = info.get("setup")
        if s:
            self.text(12, y+29, w-24, 22, "고장 {:g}% 이상  ·  정상 {:g}% 이하  ·  민감도 {}  ·  위치 보정 {}  ·  움직임 {:.2f}%".format(
                s["fault"], s["recover"], round((60-s["drop"])/5), "켬" if s["method"] == "aligned" else "끔",
                info.get("motion_pct") or 0)
                + (f'  ·  감지: {REASONS.get(info["cause"], "확인 중")}' if live and info.get("cause") else ""), 13, GRAY)
