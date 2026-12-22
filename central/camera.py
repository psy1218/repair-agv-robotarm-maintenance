"""EQ-02 window camera on the LCD. Never writes to the central model or MQTT."""
from collections import deque
import http.client
from datetime import datetime
import json
from pathlib import Path
import threading
import time

from central.dashboard import QtCore, QtGui
from central.recorder import MEDIA
from central.touch import BLUE, BOX, EDGE, GOLD, GRAY, GREEN, INK, RED, Canvas

Qt = QtCore.Qt
STALE = 1.0
LIMITS = 2.0, .5  # Detector defaults: fault at or above, recovered at or below, percent.
REASONS = {
    "MOTION": "움직임 감지", "MARK MOVING": "얼룩 위치 변화", "SETTLING": "화면 안정 대기",
    "OBSTRUCTION": "창 가려짐", "BACKGROUND": "창 앞 물체 감지", "SCENE CHANGE": "장면이 크게 바뀜",
    "LIGHT": "조명 변화", "CLIPPED": "너무 어둡거나 밝음", "SHIFT": "카메라 위치 틀어짐",
    "ROI CLIPPED": "검사 영역 벗어남", "NO ANCHORS": "기준점 부족", "TRACK LOST": "기준점 놓침",
    "UNSTABLE": "위치 보정 불안정", "TOOL": "작업 중 수동 보류", "PRESS B ON CLEAN PET": "깨끗한 기준 사진 필요",
    "STALE": "오래된 영상", "REPLAY": "영상 순서 오류", "FROZEN": "카메라 화면 멈춤", "SIZE": "영상 크기 오류"}

ANSWERS = {
    "TOOL": "판정 잠시 멈춤을 먼저 꺼 주세요", "NO FRAME": "새 영상이 없습니다", "BUSY": "잠시 후 다시 눌러 주세요",
    "BAD REFERENCE": "기준으로 쓰기 어려운 화면입니다. 조명과 위치를 확인하세요", "BAD VALUE": "쓸 수 없는 값입니다",
    "FAILED": "설비2 Pi에 저장하지 못했습니다", "TIMEOUT": "카메라 응답이 없어 적용하지 않았습니다",
    "NO LINK": "응답을 받지 못했습니다. 현재 값을 확인하세요"}


def verdict(info):
    """One line for the operator. A held verdict never shows as normal."""
    if info.get("sensor_valid"):
        fault = info.get("status") == "FAULT"
        return ("오염 확정" if fault else "정상 확정"), RED if fault else GREEN
    if info.get("reason") == "CHECK":
        return f'확인 중 {info.get("count")}/{info.get("confirm")}', BLUE
    if info.get("reason") == "BAND":
        return "보류: 기준 사이 값", GOLD
    reason = REASONS.get(info.get("reason"), str(info.get("reason")))
    return f"보류: {reason}", GOLD


def reading(current, now):
    """Left card of the equipment page. A held or lost verdict never shows as normal."""
    card = dict(live=False, fault=False, code="E202", icon="?", color=GRAY, word="카메라 끊김", note="판정값 없음", value=None)
    if current is None or now-current[2] > STALE:
        return card
    info = current[1]
    card.update(live=True, value=info.get("pct"))
    if info.get("sensor_valid"):
        fault = info.get("status") == "FAULT"
        card.update(fault=fault, color=RED if fault else GREEN, word="고장" if fault else "정상", icon="!" if fault else "✓",
                    note="필요 작업  표면 청소" if fault else "검사창 깨끗함")
    elif info.get("reason") == "CHECK":
        card.update(color=BLUE, icon="?", word="확인 중", note=f'연속 확인 {info.get("count")}/{info.get("confirm")}')
    else:
        card.update(color=GOLD, icon="!", word="판정 보류", note=verdict(info)[0].replace("보류: ", ""))
    return card


class Feed(QtCore.QObject):
    """Requests one newest frame at a time, so a slow link drops frames instead of adding delay."""
    ready = QtCore.Signal()
    answered = QtCore.Signal(str, str)
    old_reference = QtCore.Signal()

    def __init__(self, address):
        super().__init__()
        self.host, _, port = address.partition(":")
        self.port = int(port or 8770)
        self.latest = None  # image, info, local monotonic time of capture
        self.reference = None
        self.linked = False
        self.waiting = False
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="eq02-camera", daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(3)

    def run(self):
        while not self.stop.is_set():
            link = http.client.HTTPConnection(self.host, self.port, timeout=2)
            seq = -1
            try:
                while not self.stop.is_set():
                    seq = self.fetch(link, seq)
            except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
                self.linked = False
            finally:
                link.close()
            self.stop.wait(.5)

    def request(self, method, path, body=None):
        link = http.client.HTTPConnection(self.host, self.port, timeout=5)
        try:
            link.request(method, path, body)
            reply = link.getresponse()
            data = reply.read()
            if reply.status != 200:
                raise ValueError(f"camera HTTP {reply.status}")
            return data
        finally:
            link.close()

    def ask(self, action, value=None):
        """Off the Qt thread, so a slow camera Pi never blocks STOP."""
        def work():
            try:
                body = json.dumps(dict(action=action, value=value))
                answer = str(json.loads(self.request("POST", "/control", body))["answer"])
            except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
                answer = "NO LINK"
            if not self.stop.is_set():
                self.answered.emit(action, answer)
        threading.Thread(target=work, daemon=True).start()

    def fetch_reference(self):
        self.reference = None

        def work():
            try:
                image = QtGui.QImage.fromData(self.request("GET", "/reference"), "JPG")
            except (OSError, http.client.HTTPException, ValueError):
                return
            if not self.stop.is_set():
                self.reference = image
                self.old_reference.emit()
        threading.Thread(target=work, daemon=True).start()

    def fetch(self, link, seq):
        begin = time.monotonic()
        link.request("GET", f"/frame?after={seq}")
        reply = link.getresponse()
        data = reply.read()
        if reply.status == 204:
            self.linked = True
            return seq
        if reply.status != 200:
            raise ValueError(f"camera HTTP {reply.status}")
        now = time.monotonic()
        info = json.loads(reply.getheader("X-Frame"))
        image = QtGui.QImage.fromData(data, "JPG")
        if image.isNull():
            raise ValueError("unreadable camera frame")
        # Both directions of the network count as delay, so this is an upper bound without clock sync.
        delay = info["age"] + max(0, now-begin-info["hold"])
        self.latest = image, info, now-delay
        self.linked = True
        if not self.waiting:
            self.waiting = True
            self.ready.emit()
        return info["seq"]


class Photos:
    """Dirtiest confirmed picture before cleaning, first confirmed clean picture after it."""

    def __init__(self, folder):
        self.folder, self.pair, self.open = Path(folder), [None, None], False
        try:
            before = max(self.folder.glob("*_before_*.jpg"), default=None)
            if before:
                stamp = before.name.split("_")[0]
                after = next(self.folder.glob(stamp + "_after_*.jpg"))
                at = datetime.strptime(stamp, "%Y%m%d-%H%M%S").strftime("%m-%d %H:%M")
                pair = [(QtGui.QImage(str(p)), at, float(p.stem.split("_")[2])) for p in (before, after)]
                if not any(image.isNull() for image, _, _ in pair):
                    self.pair = pair
        except (OSError, ValueError, StopIteration, IndexError):
            pass

    def see(self, image, info):
        value = info.get("pct")
        if not info.get("sensor_valid") or info.get("reason") != "OK" or value is None:
            return
        if info["status"] == "FAULT":
            if not self.open:
                self.pair, self.open = [None, None], True
            if self.pair[0] is None or value >= self.pair[0][2]:
                self.pair[0] = self.shot(image, info)
        elif self.open:
            self.pair[1], self.open = self.shot(image, info), False
            self.save()

    @staticmethod
    def shot(image, info):
        roi = (info.get("setup") or {}).get("roi")
        if roi:
            k = image.width()/1280
            image = image.copy(*(round(v*k) for v in roi))
        return image, datetime.now().strftime("%m-%d %H:%M"), info["pct"]

    def save(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            for name, (image, _, value) in zip(("before", "after"), self.pair):
                image.save(str(self.folder/f"{stamp}_{name}_{value:.2f}.jpg"), "JPG", 92)
        except OSError:
            pass  # The pictures stay on screen even if the card is full.


class Live(Canvas):
    WINDOW = 30  # Seconds shown on the live graph.
    TOP = 10  # Percent at full scale. The marked X measured about 4 to 5.

    @property
    def photos(self):
        return self.album.pair

    @property
    def limits(self):
        setup = self.feed.latest and self.feed.latest[1].get("setup")
        return (setup["fault"], setup["recover"]) if setup else LIMITS

    def card(self):
        return reading(self.feed.latest, time.monotonic())

    def __init__(self, model, feed, parent):
        super().__init__(model)
        self.setParent(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.feed = feed
        self.samples = deque(maxlen=600)  # local monotonic time, percent or None, confirmed
        self.album = Photos(MEDIA/"photos")
        feed.ready.connect(self.show_frame)

    @QtCore.Slot()
    def show_frame(self):
        self.feed.waiting = False
        image, info, now = self.feed.latest
        self.album.see(image, info)
        if not self.samples or now-self.samples[-1][0] >= .15:
            value = info.get("live_pct")
            self.samples.append((now, info.get("pct") if value is None else value, bool(info.get("sensor_valid"))))
        self.update()

    def draw(self, w, h):
        self.p.fillRect(self.rect(), QtGui.QColor("#0a1322"))
        self.box(0, 0, w, h)
        current = self.feed.latest
        age = time.monotonic()-current[2] if current else None
        live = current is not None and age <= STALE
        self.text(12, 4, 150, 22, "실제 카메라", 14, INK, True)
        state = f'{age*1000:.0f} ms · {current[1].get("fps") or 0:.0f} FPS' if live else "실시간 아님"
        self.text(w-162, 4, 150, 22, state, 12, GREEN if live else GOLD, False, Qt.AlignRight)
        room = QtCore.QRectF(8, 28, w-16, h-56)
        size = QtCore.QSizeF(16, 9).scaled(room.size(), Qt.KeepAspectRatio)
        area = QtCore.QRectF(room.center().x()-size.width()/2, room.top(), size.width(), size.height())
        self.p.fillRect(area, QtGui.QColor("#0d192b"))
        if current:
            self.p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            self.p.drawImage(area, current[0])
        if not live:
            # A frozen picture must not pass for the live window.
            self.p.fillRect(area, QtGui.QColor(10, 19, 34, 200))
            text = "새 영상 없음" if self.feed.linked else "카메라 Pi 연결 안 됨"
            self.text(area.x(), area.center().y()-24, area.width(), 26, text, 16, GOLD, True, Qt.AlignHCenter)
            if current:
                self.text(area.x(), area.center().y()+2, area.width(), 22, f"마지막 영상 {age:.0f}초 전", 13,
                          GRAY, False, Qt.AlignHCenter)
            return
        info = current[1]
        text, color = verdict(info)
        pct = info.get("pct")
        self.text(12, h-26, w-90, 22, text, 14, color, True)
        self.text(w-78, h-26, 66, 22, "—" if pct is None else f"{pct:.1f}%", 16, INK, True, Qt.AlignRight)


def attach(window, address):
    feed = Feed(address)
    window.touch.pictures["EQ-02"].connect_camera(Live, feed)
    window.touch.painted.append(window.touch.pictures["EQ-02"].live)
    window.touch.factory.camera = window.touch.pictures["EQ-02"].live
    from central import camera_page
    window.camera_page, window.camera_button = camera_page.attach(window, feed, window.layout())
    feed.start()
    return feed
