"""Records the dashboard window itself to Motion JPEG AVI. Runs until the operator stops it.

No extra package is needed on the Pi. Only this window is recorded, never other programs.
"""
from datetime import datetime
from pathlib import Path
import queue
import shutil
import struct
import threading
import time

from central.dashboard import QtCore, QtWidgets as W

MEDIA = Path.home()/"repair-media"
FPS = 10
PART = 1_000_000_000  # A new file starts here, because players limit plain AVI to about 2 GB.
SPARE = 500_000_000   # The database and the OS on the same card still need room.


class Avi:
    """The header is refreshed while recording, so a power cut leaves a playable file."""

    def __init__(self, path, width, height, fps):
        self.file = open(path, "xb")
        self.size, self.fps, self.index = (width, height), fps, []
        self.largest = 0
        self.header()
        self.end = self.file.tell()

    def header(self):
        (w, h), n = self.size, len(self.index)
        main = struct.pack("<14I", 1_000_000//self.fps, self.largest*self.fps, 0, 0x10, n, 0, 1, self.largest, w, h, 0, 0, 0, 0)
        stream = b"vidsMJPG" + struct.pack("<IHHIIIIIIII4H", 0, 0, 0, 0, 1, self.fps, 0, n, self.largest,
                                          0xffffffff, 0, 0, 0, w, h)
        bitmap = struct.pack("<IiiHH4sIiiII", 40, w, h, 1, 24, b"MJPG", w*h*3, 0, 0, 0, 0)
        chunk = lambda name, data: name + struct.pack("<I", len(data)) + data
        streams = chunk(b"LIST", b"strl" + chunk(b"strh", stream) + chunk(b"strf", bitmap))
        headers = chunk(b"LIST", b"hdrl" + chunk(b"avih", main) + streams)
        movie = sum(size + (size & 1) + 8 for _, size in self.index) + 4
        total = 4 + len(headers) + 8 + movie
        self.file.seek(0)
        self.file.write(b"RIFF" + struct.pack("<I", total) + b"AVI " + headers + b"LIST" + struct.pack("<I", movie) + b"movi")

    def add(self, data):
        offset = 4 + sum(self.index[-1]) + (self.index[-1][1] & 1) + 4 if self.index else 4
        self.file.write(b"00dc" + struct.pack("<I", len(data)) + data + b"\0"*(len(data) & 1))
        self.index.append((offset, len(data)))
        self.largest = max(self.largest, len(data))
        self.end = self.file.tell()

    def refresh(self):
        self.header()
        self.file.seek(self.end)
        self.file.flush()

    def close(self):
        self.header()
        self.file.seek(self.end)
        rows = b"".join(b"00dc" + struct.pack("<III", 0x10, offset, size) for offset, size in self.index)
        self.file.write(b"idx1" + struct.pack("<I", len(rows)) + rows)
        total = self.file.tell() - 8
        self.file.seek(4)
        self.file.write(struct.pack("<I", total))
        self.file.close()


class Recorder(QtCore.QObject):
    failed = QtCore.Signal(str)

    def __init__(self, window, folder=None):
        super().__init__(window)
        self.window, self.folder = window, Path(folder or MEDIA/"recordings")
        self.began = self.thread = self.queue = None
        self.buttons = []
        self.timer = QtCore.QTimer(self)
        self.timer.setTimerType(QtCore.Qt.PreciseTimer)
        self.timer.timeout.connect(self.shoot)
        self.failed.connect(self.fail)
        window.recorder = self

    @property
    def active(self):
        return self.began is not None

    def clock(self):
        seconds = int(time.monotonic()-self.began)
        hours = f"{seconds//3600}:" if seconds >= 3600 else ""
        return f"{hours}{seconds//60 % 60:02d}:{seconds % 60:02d}"

    def button(self, button=None):
        button = button or W.QPushButton()
        button.setText("화면 녹화 시작")
        button.setObjectName("record")
        button.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        button.clicked.connect(lambda checked=False: self.toggle())
        self.buttons.append(button)
        return button

    def toggle(self):
        self.stop() if self.active else self.start()
        self.window.refresh()

    def label(self):
        for button in self.buttons:
            button.setText("녹화 중지  " + self.clock() if self.active else "화면 녹화 시작")

    def start(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.folder).free < SPARE:
                raise OSError("저장 공간 부족")
        except OSError as error:
            self.window.model.record(f"녹화 시작 실패 · {error}")
            return
        self.began = time.monotonic()
        self.queue = queue.Queue(FPS*2)
        self.thread = threading.Thread(target=self.write, args=(self.queue, self.window.width(), self.window.height()),
                                       name="lcd-recorder", daemon=True)
        self.thread.start()
        self.timer.start(1000//FPS)
        self.window.model.record("화면 녹화 시작")

    def shoot(self):
        # Only the grab needs the Qt thread. A slow card drops frames instead of slowing STOP.
        if self.active and not self.queue.full():
            slot = int((time.monotonic()-self.began)*FPS)
            self.queue.put_nowait((slot, self.window.grab().toImage()))

    def stop(self):
        if not self.active:
            return
        self.timer.stop()
        self.began = None
        self.queue.put(None)
        self.thread.join(10)
        self.window.model.record(f"화면 녹화 저장 · {self.folder}")

    @QtCore.Slot(str)
    def fail(self, reason):
        if self.active:
            self.timer.stop()
            self.began = None
            self.window.model.record("녹화 중단 · " + reason)

    def path(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return next(p for p in (self.folder/f"lcd-{stamp}{tail}.avi" for tail in ("", *(f"-{i}" for i in range(2, 99))))
                    if not p.exists())

    def write(self, frames, width, height):
        movie, last, slot = None, None, 0
        try:
            while True:
                item = frames.get()
                if item is None:
                    return
                due, image = item
                if image.width() != width or image.height() != height:
                    image = image.scaled(width, height)
                data = QtCore.QByteArray()
                buffer = QtCore.QBuffer(data)
                buffer.open(QtCore.QIODevice.WriteOnly)
                image.save(buffer, "JPG", 85)
                buffer.close()
                data = bytes(data)
                if movie is None or movie.end > PART:
                    if movie:
                        movie.close()
                        movie = None
                    movie = Avi(self.path(), width, height, FPS)
                # A late frame repeats the previous picture, so playback keeps real time.
                while last is not None and slot < due:
                    movie.add(last)
                    slot += 1
                if last is None or slot == due:
                    movie.add(data)
                    slot = due+1
                last = data
                if slot % (FPS*5) == 0:
                    movie.refresh()
                    if shutil.disk_usage(self.folder).free < SPARE:
                        self.failed.emit("저장 공간 부족")
                        return
        except (OSError, struct.error) as error:
            self.failed.emit(str(error))
        finally:
            if movie:
                try:
                    movie.close()
                except OSError:
                    pass
