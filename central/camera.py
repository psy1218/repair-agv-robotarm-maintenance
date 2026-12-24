"""EQ-02 window camera on the LCD. Never writes to the central model or MQTT."""
from collections import deque
import http.client
from datetime import datetime
import json
from pathlib import Path
import threading
import time

from central.camera_log import Log, PhotoPage
from central.dashboard import QtCore, QtGui, QtWidgets as W
from central.recorder import MEDIA
from central.touch import BLUE, BOX, EDGE, GOLD, GRAY, GREEN, INK, RED, Canvas

Qt = QtCore.Qt
STALE = 1.0
LIMITS = 2.0, .5  # Detector defaults: fault at or above, recovered at or below, percent.
REASONS = {
    "MOTION": "움직임 감지", "MARK MOVING": "얼룩이 움직임", "SETTLING": "화면이 멈추길 기다림",
    "OBSTRUCTION": "창이 가려짐", "BACKGROUND": "창 앞 물체 감지", "SCENE CHANGE": "화면이 크게 바뀜",
    "LIGHT": "밝기가 달라짐", "CLIPPED": "너무 어둡거나 밝음", "SHIFT": "카메라가 움직였음",
    "ROI CLIPPED": "카메라가 움직였음", "NO ANCHORS": "기준 사진 다시 찍기 필요", "TRACK LOST": "기준 사진과 화면이 다름",
    "UNSTABLE": "기준 사진과 화면이 다름", "TOOL": "판정 잠시 멈춤 켜짐", "PRESS B ON CLEAN PET": "깨끗한 기준 사진 필요",
    "STALE": "오래된 영상", "REPLAY": "영상 순서 오류", "FROZEN": "카메라 화면 멈춤", "SIZE": "영상 크기 오류"}

# An object at the window is normal work, so these only mean that inspection waits.
WORK = ("MOTION", "MARK MOVING", "SETTLING", "CHECK", "OBSTRUCTION", "BACKGROUND", "SCENE CHANGE")
# Also caused by an object, but with a free window the camera itself needs a look.
MISFIT = ("UNSTABLE", "TRACK LOST", "SHIFT", "ROI CLIPPED", "LIGHT", "CLIPPED", "STALE", "REPLAY", "FROZEN")


class Steady:
    """Turns reasons that change many times a second into one operating state and one calm cause."""
    PATIENCE, DWELL = 60.0, 3.0  # Seconds of misfit before asking for service, and between changes of the cause.

    def __init__(self):
        self.began = self.misfit = self.named = None

    def see(self, info, now):
        """State for the operator pages, cause for the analysis page. A confirmed verdict is never delayed."""
        reason = info.get("reason")
        if info.get("sensor_valid") or reason not in WORK+MISFIT:
            self.began = self.misfit = None
            return reason, None
        if self.began is None:
            self.began, self.named, self.seen = now, (now, reason), deque()
        self.seen.append((now, reason))
        while now-self.seen[0][0] > self.DWELL:
            self.seen.popleft()
        if now-self.named[0] >= self.DWELL:
            reasons = [r for _, r in self.seen]
            self.named = now, max(set(reasons), key=reasons.count)
        if self.named[1] not in MISFIT:
            self.misfit = None
        elif self.misfit is None:
            self.misfit = now
        late = self.misfit is not None and now-self.misfit >= self.PATIENCE
        return "SERVICE" if late else "WAIT", self.named[1]


class Held:
    """Clock time of the last confirmed clean window, for as long as it may stand in for a covered one."""
    KEEP = 30.0  # Seconds. Someone walking past. A longer block may hide new dirt, so it must not look normal.

    def __init__(self):
        self.seen = None

    def see(self, info, now):
        if info.get("sensor_valid") and info.get("status") == "NORMAL":
            self.seen = now, datetime.now().strftime("%H:%M")
        elif info.get("last") != "NORMAL":
            self.seen = None  # A fault or a new reference picture ends it.
        return self.seen[1] if self.seen and now-self.seen[0] < self.KEEP else None


ANSWERS = {
    "TOOL": "판정 잠시 멈춤을 먼저 꺼 주세요", "NO FRAME": "새 영상이 없습니다", "BUSY": "잠시 후 다시 눌러 주세요",
    "BAD REFERENCE": "기준으로 쓰기 어려운 화면입니다. 조명과 위치를 확인하세요", "BAD VALUE": "쓸 수 없는 값입니다",
    "FAILED": "설비2 Pi에 저장하지 못했습니다", "TIMEOUT": "카메라 응답이 없어 적용하지 않았습니다",
    "NO LINK": "응답을 받지 못했습니다. 현재 값을 확인하세요"}


def state(info):
    """fault, color, icon, word, note. An open fault stays until a clean window is confirmed, like a plant alarm."""
    last_fault = info.get("last") == "FAULT"
    if info.get("sensor_valid"):
        if info.get("status") == "FAULT":
            return True, RED, "!", "고장", "필요 작업  표면 청소"
        return False, GREEN, "✓", "정상", "검사창 깨끗함"
    shown = info.get("shown", info.get("reason"))
    if info.get("held") and not last_fault and shown in WORK+MISFIT+("WAIT", "SERVICE"):
        return False, GREEN, "✓", "정상", "마지막 확인 " + info["held"]
    if shown == "TOOL":
        return False, GOLD, "!", "검사 일시정지", "카메라 설정에서 해제"
    if shown in WORK+MISFIT+("WAIT",):
        if last_fault:
            return True, RED, "!", "고장", "청소 후 자동 재검사"
        return False, BLUE, "…", "감시 중", "창 앞이 비면 자동 판정"
    if shown == "BAND":
        if last_fault:
            return True, RED, "!", "고장", "얼룩이 아직 남음"
        return False, GOLD, "!", "주의", "오염 증가"
    note = "카메라 위치·조명 확인" if shown == "SERVICE" else REASONS.get(shown, str(shown))
    return last_fault, RED if last_fault else GOLD, "!", "고장" if last_fault else "점검 필요", note


def verdict(info):
    """One line under the live picture. Normal without a fresh verdict always carries its time."""
    if info.get("sensor_valid"):
        fault = info.get("status") == "FAULT"
        return ("오염 확정" if fault else "정상 확정"), RED if fault else GREEN
    fault, color, _, word, note = state(info)
    return (note if fault else word if color == BLUE else f"{word} · {note}"), color


def reading(current, now):
    """Left card of the equipment page. A lost camera never shows as normal."""
    card = dict(live=False, fault=False, code="E202", icon="?", color=GRAY, word="카메라 끊김", note="판정값 없음", value=None)
    if current is None or now-current[2] > STALE:
        return card
    fault, color, icon, word, note = state(current[1])
    card.update(live=True, value=current[1].get("pct"), fault=fault, color=color, icon=icon, word=word, note=note,
                held=None if current[1].get("sensor_valid") or word != "정상" else current[1].get("held"))
    return card


class Feed(QtCore.QObject):
    """Requests one newest frame at a time, so a slow link drops frames instead of adding delay."""
    ready = QtCore.Signal()
    answered = QtCore.Signal(str, str)
    old_reference = QtCore.Signal()

    def __init__(self, address, path="/frame"):
        super().__init__()
        self.path = path
        self.steady, self.held = Steady(), Held()
        self.wanted = threading.Event()
        self.wanted.set()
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
            if not self.wanted.wait(.2):
                continue
            link = http.client.HTTPConnection(self.host, self.port, timeout=2)
            seq = -1
            try:
                while self.wanted.is_set() and not self.stop.is_set():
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
        link.request("GET", f"{self.path}?after={seq}")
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
        info["shown"], info["cause"] = self.steady.see(info, now)
        info["held"] = self.held.see(info, now)
        self.latest = image, info, now-delay
        self.linked = True
        if not self.waiting:
            self.waiting = True
            self.ready.emit()
        return info["seq"]


def boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""  # Not Linux, such as the development PC.


class Photos:
    """Dirtiest confirmed picture before cleaning, first confirmed clean picture after it.

    A new boot starts with empty pictures. A program restart in the same boot shows the last pair again.
    The files are never deleted.
    """

    def __init__(self, folder):
        self.folder, self.pair, self.open, self.saved = Path(folder), [None, None], False, None
        try:
            if (self.folder/"boot.txt").read_text() != boot_id():
                return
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
        self.saved = None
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
            (self.folder/"boot.txt").write_text(boot_id())
            self.saved = stamp
        except OSError:
            pass  # The pictures stay on screen even if the card is full.

    def keep(self, image):
        """What the person saw when confirming the window."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            return stamp if image.save(str(self.folder/f"{stamp}_checked.jpg"), "JPG", 92) else None
        except OSError:
            return None


class Live(Canvas):
    WINDOW = 30  # Seconds shown on the live graph.
    HOLD = 600.0  # Seconds a person's confirmation stands in for the camera.
    TOP = 10  # Percent at full scale. The marked X measured about 4 to 5.

    @property
    def photos(self):
        return self.album.pair

    @property
    def limits(self):
        setup = self.feed.latest and self.feed.latest[1].get("setup")
        return (setup["fault"], setup["recover"]) if setup else LIMITS

    def card(self):
        now = time.monotonic()
        card = reading(self.feed.latest, now)
        if card["word"] == "점검 필요" and self.checked and now-self.checked[0] < self.HOLD:
            # Blue, never green: a person said so, the camera did not.
            card.update(color=BLUE, icon="✓", word="이상 없음", note="관리자 확인 " + self.checked[1])
        return card

    def confirm(self):
        """Only for a window the camera cannot judge. An open fault needs a clean window."""
        if self.card()["word"] != "점검 필요":
            return
        self.checked = time.monotonic(), datetime.now().strftime("%H:%M")
        self.log.check(self.album.keep(self.feed.latest[0]))

    def __init__(self, model, feed, parent):
        super().__init__(model)
        self.setParent(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.feed = feed
        self.checked = None  # local monotonic time and wall clock of a person's confirmation
        self.samples = deque(maxlen=600)  # local monotonic time, percent or None, confirmed
        self.album = Photos(MEDIA/"photos")
        self.log = Log(MEDIA/"camera-faults.sqlite", boot_id())
        feed.ready.connect(self.show_frame)

    @QtCore.Slot()
    def show_frame(self):
        self.feed.waiting = False
        image, info, now = self.feed.latest
        if info.get("sensor_valid"):
            self.checked = None  # The camera can judge again.
        self.album.see(image, info)
        self.log.see(info, now, self.album.saved)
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
        card = self.card()
        if card["word"] == "이상 없음":
            text, color = f'이상 없음 · {card["note"]}', BLUE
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
    from central import camera_detail
    second = window.camera_detail_feed = Feed(address, "/detail")
    second.wanted.clear()
    window.camera_detail, window.detail_button = camera_page.add_page(
        window, window.layout(), "상세 보기", lambda leave: camera_detail.Page(window.model, second, feed, leave))
    second.start()
    live = window.touch.pictures["EQ-02"].live
    window.confirm_button = W.QPushButton("이상 없음 확인")
    window.confirm_button.setObjectName("trial")
    window.confirm_button.clicked.connect(lambda checked=False: (live.confirm(), window.refresh()))
    window.confirm_button.hide()
    window.touch.rows["EQ-02"].addWidget(window.confirm_button)
    window.timer.timeout.connect(lambda: window.confirm_button.setVisible(live.card()["word"] == "점검 필요"))
    past = window.camera_past = PhotoPage(window.model, live.log, live.album.folder, window.touch.tabs)
    past.hide()
    window.layout().addWidget(past, 1)
    window.touch.painted.append(past)
    window.touch.history.anchorClicked.connect(lambda link: past.open(int(link.toString())))
    feed.start()
    return feed
