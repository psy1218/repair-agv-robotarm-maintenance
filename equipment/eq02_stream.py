"""Newest-frame-only view and settings of the EQ-02 camera for the central display. No MQTT.

The viewer asks for one frame at a time, so old frames never queue in a socket buffer.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import threading
import time
from urllib.parse import parse_qs, urlparse

import cv2 as cv
import numpy as np

WIDTH, HEIGHT = 640, 360


def boottime():
    """Same clock as the Picamera2 SensorTimestamp."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def render(frame, mask, roi, quality=80, center=None):
    """Shrink first, then tint the mask red and outline the inspected region."""
    x, y, w, h = roi
    kx, ky = WIDTH/frame.shape[1], HEIGHT/frame.shape[0]
    out = cv.resize(frame, (WIDTH, HEIGHT), interpolation=cv.INTER_AREA)
    left, top = round(x*kx), round(y*ky)
    right, bottom = min(WIDTH, round((x+w)*kx)), min(HEIGHT, round((y+h)*ky))
    small = cv.resize(mask, (right-left, bottom-top), interpolation=cv.INTER_AREA) >= 64
    part = out[top:bottom, left:right]
    part[small] = (part[small]*.27 + np.array((0, 0, 255))*.73).astype(np.uint8)
    cv.rectangle(out, (left, top), (right-1, bottom-1), (60, 220, 200), 1)
    if center:  # Ink counts only in here.
        a, b, c, d = center
        cv.rectangle(out, (round(a*kx), round(b*ky)), (round((a+c)*kx)-1, round((b+d)*ky)-1), (255, 190, 90), 2)
    ok, data = cv.imencode(".jpg", out, [cv.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise IOError("JPEG encoding failed")
    return data.tobytes()


def render_detail(frame, mask, roi, measured, quality=80):
    """Original, inspected area, mask and overlay in one picture, so all four show the same moment."""
    x, y, w, h = roi
    crop = frame[y:y+h, x:x+w]
    k = min(WIDTH/w, HEIGHT/h)
    size = max(1, round(w*k)), max(1, round(h*k))
    small = cv.resize(crop, size, interpolation=cv.INTER_AREA)
    marks = cv.resize(mask, size, interpolation=cv.INTER_AREA) >= 64
    overlay = small.copy()
    if measured:
        overlay = cv.addWeighted(small, .80, np.full_like(small, (35, 165, 45)), .20, 0)
        overlay[marks] = (small[marks]*.27 + np.array((0, 0, 255))*.73).astype(np.uint8)
    whole = cv.resize(frame, (WIDTH, HEIGHT), interpolation=cv.INTER_AREA)
    kx, ky = WIDTH/frame.shape[1], HEIGHT/frame.shape[0]
    cv.rectangle(whole, (round(x*kx), round(y*ky)), (round((x+w)*kx)-1, round((y+h)*ky)-1), (60, 220, 200), 2)
    out = np.zeros((2*HEIGHT, 2*WIDTH, 3), np.uint8)
    tiles = []
    for i, picture in enumerate((whole, small, cv.cvtColor(marks.astype(np.uint8)*255, cv.COLOR_GRAY2BGR), overlay)):
        left, top = (i % 2)*WIDTH, (i//2)*HEIGHT
        high, wide = picture.shape[:2]
        out[top:top+high, left:left+wide] = picture
        tiles.append([left, top, wide, high])
    ok, data = cv.imencode(".jpg", out, [cv.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise IOError("JPEG encoding failed")
    return data.tobytes(), tiles


class Command:
    def __init__(self, action, value):
        self.action, self.value = action, value
        self.lock, self.done = threading.Lock(), threading.Event()
        self.expired, self.answer = False, "TIMEOUT"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 10

    def allowed(self):
        if self.client_address[0] in self.server.allow:
            return True
        self.close_connection = True
        self.send_error(403)
        return False

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.close_connection = True
        if not self.allowed():
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
            if self.path != "/control" or not 0 < size <= 1000:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            command = Command(data["action"], data.get("value"))
        except (ValueError, KeyError, TypeError, AttributeError):
            self.send_error(400)
            return
        self.reply(json.dumps(dict(answer=self.server.ask(command))).encode(), "application/json")

    def do_GET(self):
        begin = time.monotonic()
        url = urlparse(self.path)
        if not self.allowed():
            return
        if url.path == "/reference":
            path = self.server.reference
            image = cv.imdecode(np.fromfile(path, np.uint8), 1) if path and Path(path).exists() else None
            if image is None:
                self.send_error(404)
                return
            small = cv.resize(image, (WIDTH, HEIGHT), interpolation=cv.INTER_AREA)
            self.reply(cv.imencode(".jpg", small)[1].tobytes(), "image/jpeg")
            return
        if url.path not in ("/frame", "/detail"):
            self.send_error(404)
            return
        try:
            after = int(parse_qs(url.query).get("after", ["-1"])[0])
        except ValueError:
            self.send_error(400)
            return
        item = self.server.newest(after)
        if item is None:
            self.send_response(204)
            self.end_headers()
            return
        seq, frame, mask, roi, info, stamp, center = item
        if url.path == "/detail":
            body, tiles = render_detail(frame, mask, roi, info["measured"])
            info = dict(info, tiles=tiles)
        else:
            body = render(frame, mask, roi, center=center)
        # Durations only. The two Pi clocks are never compared.
        info = dict(info, seq=seq, age=self.server.clock()-stamp, hold=time.monotonic()-begin)
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame", json.dumps(info, default=float))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Stream(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, allow, host="0.0.0.0", clock=boottime, reference=None):
        super().__init__((host, port), Handler)
        self.allow, self.clock = set(allow), clock
        self.reference = reference
        self.commands = queue.Queue(8)
        self.item, self.seq = None, 0
        self.fresh = threading.Condition()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # A viewer that disconnects must not disturb the detector terminal.

    def ask(self, command, wait=3):
        """A request that timed out is never carried out later."""
        try:
            self.commands.put_nowait(command)
        except queue.Full:
            return "BUSY"
        if not command.done.wait(wait):
            with command.lock:
                command.expired = not command.done.is_set()
        return command.answer

    def serve(self, perform):
        """Called by the detector loop, the only owner of the settings."""
        while True:
            try:
                command = self.commands.get_nowait()
            except queue.Empty:
                return
            with command.lock:
                if command.expired:
                    continue
                try:
                    command.answer = perform(command.action, command.value)
                except (OSError, cv.error) as error:
                    print("Setting failed", error, flush=True)
                    command.answer = "FAILED"
                command.done.set()

    def put(self, frame, mask, cfg, result, stamp, setup=None):
        """Called by the detector loop. Stores references only; encoding runs in the viewer's thread."""
        info = {key: result.get(key) for key in ("status", "reason", "last", "count", "fps", "sensor_valid", "live_pct",
                                               "measured", "motion_pct")}
        info.update(pct=result.get("contamination", result.get("sample_pct")), confirm=cfg["confirm"], setup=setup)
        with self.fresh:
            self.seq += 1
            self.item = (self.seq, frame, mask, tuple(cfg["roi"]), info, stamp, cfg.get("center"))
            self.fresh.notify_all()

    def newest(self, after, wait=.7):
        with self.fresh:
            if self.fresh.wait_for(lambda: self.item and self.item[0] != after, wait):
                return self.item
        return None

    def close(self):
        self.shutdown()
        self.server_close()
