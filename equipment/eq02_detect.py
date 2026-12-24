"""EQ-02 camera bench. No MQTT or actuator control. --stream adds the central display and its settings page."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import queue
import threading
import time
import zlib
from collections import deque
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone

import cv2 as cv
import numpy as np

if __package__:
    from . import eq02_preview as preview
else:
    import eq02_preview as preview


# Trial values for the 1280x720 PET captures. Not production calibration.
DEFAULT = dict(roi=[280, 25, 760, 670], center=None, drop=35, fault=2.0, recover=0.5,
               confirm=3, method="aligned", ttl=1.0, quiet_sec=0.7,
               motion_drop=16, motion_pct=0.20, local_pct=2.0, min_iou=0.70, block_pct=70)
TITLE = "EQ-02 | PET bench"


def write_png(path, data):
    ok, buf = cv.imencode(".png", data)
    if not ok:
        raise IOError(str(path))
    path.write_bytes(buf.tobytes())


def read_png(path):
    a = cv.imdecode(np.fromfile(path, np.uint8), cv.IMREAD_COLOR)
    if a is None or a.shape != (720, 1280, 3):
        raise ValueError("Expected 1280x720 BGR: " + str(path))
    return a


def region(cfg):
    x, y, w, h = cfg["roi"]
    if min(x, y) < 0 or min(w, h) < 32 or x+w > 1280 or y+h > 720:
        raise ValueError("ROI outside frame or too small")
    return np.s_[y:y+h, x:x+w]


def middle(cfg):
    """Part of the ROI where ink counts, relative to the ROI. The whole ROI still looks for robots and hands."""
    x, y, w, h = cfg["roi"]
    if cfg.get("center"):
        a, b, c, d = cfg["center"]
        left, top, right, bottom = max(a-x, 0), max(b-y, 0), min(a+c-x, w), min(b+d-y, h)
        if right-left >= 32 and bottom-top >= 32:
            return np.s_[top:bottom, left:right]
    return np.s_[0:h, 0:w]


def anchors(ref, cache=[None, None]):
    """The clean picture is fixed, so its tracking points are found once, not for every frame."""
    if cache[0] is not ref:
        cache[:] = ref, cv.goodFeaturesToTrack(ref, 160, .01, 15)
    return cache[1]


def features(gray):
    """Half size is enough for a rough match and keeps the frame rate on the Pi."""
    small = cv.resize(gray, (640, 360), interpolation=cv.INTER_AREA)
    points, marks = cv.SIFT_create(1200).detectAndCompute(small, None)
    return np.float32([p.pt for p in points]).reshape(-1, 2)*2, marks


def shaken(ref, current, cache=[None, None]):
    """Where the clean picture went when the light housing was pushed too far for small-step tracking."""
    if cache[0] is not ref:
        cache[:] = ref, features(ref)
    (old, a), (new, b) = cache[1], features(current)
    if a is None or b is None or len(old) < 15 or len(new) < 15:
        return None
    pairs = [p[0] for p in cv.BFMatcher().knnMatch(a, b, k=2) if len(p) == 2 and p[0].distance < .75*p[1].distance]
    if len(pairs) < 15:
        return None
    transform, good = cv.findHomography(old[[p.queryIdx for p in pairs]], new[[p.trainIdx for p in pairs]], cv.RANSAC, 5)
    if transform is None or not np.isfinite(transform).all() or good.sum() < max(15, .3*len(pairs)):
        return None
    corners = np.float32([[0, 0], [1280, 0], [1280, 720], [0, 720]]).reshape(-1, 1, 2)
    moved = cv.perspectiveTransform(corners, transform)
    if np.abs(moved-corners).max() > 240 or not .7 < cv.contourArea(moved)/(1280*720) < 1.4:
        return None
    return transform


def difference(ref, current, transform, roi, slack=10):
    """Darker (+) or brighter (-) than everything within a few pixels of the same place in the clean picture.

    The rough match leaves a few pixels of error, which must not become dirt at every edge behind the window.
    """
    moved = cv.warpPerspective(ref, transform, preview.SIZE, borderMode=cv.BORDER_REPLICATE)
    seen = cv.warpPerspective(np.full_like(ref, 255), transform, preview.SIZE)[roi] == 255
    if seen.mean() < .75:
        return None, 0
    now = current[roi].astype(np.int16)
    offset = int(np.median((moved[roi].astype(np.int16)-now)[seen]))
    now += offset
    core = np.ones((2*slack+1, 2*slack+1), np.uint8)
    low, high = cv.erode(moved, core)[roi].astype(np.int16), cv.dilate(moved, core)[roi].astype(np.int16)
    delta = np.where(now < low, low-now, np.where(now > high, high-now, 0)).astype(np.int16)
    delta[~seen] = 0
    return delta, offset


# Widest filled part that still counts as ink. A real drawing with filled spots had 95 px, the parked robot 160 px or more.
THICK = 130


def solid(changed, delta, side):
    """Ink is dark everywhere and not very thick. A hand, cloth or robot has a thicker core or bright parts."""
    core = cv.morphologyEx(changed, cv.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    if cv.countNonZero(cv.erode(core, np.ones((THICK, THICK), np.uint8), borderType=cv.BORDER_CONSTANT, borderValue=0)):
        return True
    bright = cv.blur(cv.inRange(delta, -255, -25), (side, side), borderType=cv.BORDER_CONSTANT)
    return int(bright.max()) * 100 >= 25 * 255


def follow(ref, current, roi):
    """The clean picture moved to a slightly shifted view, or the reason why that is not possible."""
    points = anchors(ref)
    if points is None or len(points) < 12:
        return None, "NO ANCHORS"
    tracked, ok, _ = cv.calcOpticalFlowPyrLK(ref, current, points, None)
    keep = ok.ravel() == 1
    if keep.sum() < 12:
        return None, "TRACK LOST"
    transform, inliers = cv.estimateAffinePartial2D(points[keep], tracked[keep])
    if transform is None or inliers.sum() < max(12, len(points)*.30):
        return None, "UNSTABLE"
    if (not np.isfinite(transform).all() or
            np.max(np.abs(transform[:, 2])) > 32 or
            abs(transform[0, 0]-1) > .025 or abs(transform[1, 0]) > .025):
        return None, "SHIFT"
    if np.any(cv.warpAffine(np.full_like(ref, 255), transform, preview.SIZE)[roi] < 255):
        return None, "ROI CLIPPED"
    return cv.warpAffine(ref, transform, preview.SIZE), None


def measure(ref, frame, cfg):
    """Frame-level measurements. Never imply a confirmed equipment state."""
    roi = region(cfg)
    empty = np.zeros(ref[roi].shape[:2], np.uint8)
    current = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
    patch = current[roi]
    if current.shape != ref.shape or patch.size == 0:
        return None, empty, "SIZE"
    if np.mean((patch <= 5) | (patch >= 250)) > .15:
        return None, empty, "CLIPPED"
    delta = None
    if cfg["method"] == "aligned":
        aligned, reason = follow(ref, current, roi)
        if reason == "NO ANCHORS":
            return None, empty, reason
        if reason:
            transform = shaken(ref, current)
            if transform is None:
                return None, empty, reason
            delta, offset = difference(ref, current, transform, roi)
            if delta is None:
                return None, empty, "ROI CLIPPED"
    else:
        aligned = ref
    if delta is None:
        delta = aligned[roi].astype(np.int16) - patch
        offset = int(np.median(delta))
        delta -= offset
    if abs(offset) > 30:
        return None, empty, "LIGHT"
    drop = cfg["drop"]
    if np.mean(delta <= -drop) > .08 or np.mean(np.abs(delta) >= 25) > .30:
        return None, empty, "SCENE CHANGE"
    # A parked object can be brighter OR darker than the clean scene.
    # Test dense local change against the fixed baseline even after motion stops.
    changed = cv.inRange(np.abs(delta), 25, 255)
    side = min(80, *changed.shape)
    density = cv.blur(changed, (side, side), borderType=cv.BORDER_CONSTANT)
    if int(density.max()) * 100 >= cfg["block_pct"] * 255 and solid(changed, delta, side):
        return None, empty, "BACKGROUND"
    mask = cv.inRange(delta, drop, 255)
    if cfg["method"] == "aligned":
        mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # Broad foreground can be a tool or hand. Do not infer recovery.
    if cv.countNonZero(cv.erode(mask, np.ones((THICK, THICK), np.uint8))):
        return None, empty, "OBSTRUCTION"
    part = middle(cfg)
    inside = np.zeros_like(mask)
    inside[part] = mask[part]
    return 100.0 * cv.countNonZero(inside) / mask[part].size, inside, "OK"


class SceneGuard:
    """Compare against a fixed start of the quiet interval, not just adjacent frames."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.anchor = self.mark = self.previous = None
        self.started = self.stamp = None
        self.motion = self.local = self.quiet = 0.0

    @staticmethod
    def change(gray, old):
        delta = gray.astype(np.int16) - old
        return np.abs(delta - int(np.clip(np.median(delta), -12, 12))).astype(np.uint8)

    def check(self, frame, mask, pct, stamp, cfg):
        roi = frame[region(cfg)]
        size = (roi.shape[1] // 4, roi.shape[0] // 4)
        gray = cv.cvtColor(cv.resize(roi, size, interpolation=cv.INTER_AREA),
                           cv.COLOR_BGR2GRAY)
        mark = cv.resize(mask, size, interpolation=cv.INTER_AREA) >= 128
        if (self.stamp is None or not 0 < stamp-self.stamp <= cfg["ttl"]
                or gray.shape != self.anchor.shape):
            self.clear()
            self.anchor, self.mark, self.previous = gray, mark, gray
            self.started = stamp
        self.stamp = stamp
        # Auto exposure moves the whole picture a little. Only local change is motion.
        diff = np.maximum(*(self.change(gray, old) for old in (self.anchor, self.previous)))
        self.previous = gray
        change = cv.inRange(diff, cfg["motion_drop"], 255)
        self.motion = 100.0 * cv.countNonZero(change) / diff.size
        # Also catch motion confined to the leading edge of a slow object.
        side = min(20, *change.shape)
        self.local = float(cv.blur(change, (side, side), borderType=cv.BORDER_CONSTANT).max()) * 100 / 255
        self.quiet = stamp - self.started
        reason = None
        if self.motion >= cfg["motion_pct"] or self.local >= cfg["local_pct"]:
            reason = "MOTION"
        elif pct >= cfg["fault"]:
            overlap = np.count_nonzero(mark & self.mark)
            union = np.count_nonzero(mark | self.mark)
            if not union or overlap < cfg["min_iou"] * union:
                reason = "MARK MOVING"
        if reason:
            self.anchor, self.mark, self.started = gray, mark, stamp
            self.quiet = 0.
            return reason
        return "SETTLING" if self.quiet < cfg["quiet_sec"] else "OK"


class Gate:
    def __init__(self):
        self.last = None
        self.stamp = None
        self.history = deque(maxlen=8)
        self.guard = SceneGuard()
        self.reset()

    def reset(self):
        self.guard.clear()
        self.target = None
        self.count = 0
        self.trusted = False

    def update(self, pct, reason, stamp, now, checksum, cfg, frame=None, mask=None):
        if not math.isfinite(stamp) or not 0 <= now-stamp <= cfg["ttl"]:
            reason = "STALE"
        elif self.stamp is not None and stamp <= self.stamp:
            reason = "REPLAY"
        else:
            if self.stamp is not None and stamp-self.stamp > cfg["ttl"]:
                self.reset()
            self.stamp = stamp
            if checksum in self.history:
                reason = "FROZEN"
            self.history.append(checksum)
        if reason != "OK" or pct is None:
            self.reset()
            return False, reason
        if frame is not None:
            reason = self.guard.check(frame, mask, pct, stamp, cfg)
            if reason != "OK":
                self.count = 0
                self.target = None
                self.trusted = False
                return False, reason
        target = "FAULT" if pct >= cfg["fault"] else "NORMAL" if pct <= cfg["recover"] else None
        if not target:
            self.count = 0
            self.target = None
            return self.trusted, "BAND"
        self.count = min(cfg["confirm"], self.count+1 if target == self.target else 1)
        self.target = target
        if self.count < cfg["confirm"]:
            self.trusted = False
            return False, "CHECK"
        self.last, self.trusted = target, True
        return True, "OK"


class Eraser:
    """Follows known ink while a robot stands behind the window.

    The camera is inside, so nothing outside can cover the ink: a place that turned bright was wiped.
    A dark place may be ink or a dark robot part, so it counts as dirty until it was seen bright once.
    Ink smeared to a new place is not seen here. The normal check finds it when the robot has left.
    """
    NEAR = 10  # Pixels around a point that must not be dark as ink, for small camera shifts.
    FRAMES = 3  # Bright pictures in a row before a point counts as wiped.
    LEFT = .05  # Part of the ink that may stay unproven at the end.
    SETTLE, KEEP = 1.0, 5.0  # Seconds before clean is reported, and how long it is repeated.
    BAD = ("STALE", "REPLAY", "FROZEN", "SIZE", "CLIPPED")

    def __init__(self):
        self.forget()

    def forget(self):
        self.ink = self.since = self.stamp = None

    def remember(self, gray, mask, pct):
        """Called for every confirmed fault, so it always starts from the newest free view."""
        values = gray[mask != 0]
        if not values.size:
            return self.forget()
        self.ink, self.pct, self.since = mask.copy(), pct, None
        self.core = (mask != 0) & (gray <= np.median(values))  # Soft edges of a line prove nothing.
        around = cv.dilate(gray, np.ones((61, 61), np.uint8)).astype(np.float32)
        self.dark = gray*1.3+25  # Still ink. The point itself must also be nearly as bright as the free window.
        self.level = np.maximum(self.dark, around*.65)
        self.seen = np.zeros(gray.shape, np.uint8)
        self.gone = np.zeros(gray.shape, bool)

    def check(self, gray, reason, stamp, cfg):
        """status, percent left and its picture, or None when nothing is known."""
        if self.ink is None or reason in self.BAD:
            return None
        if gray.shape != self.ink.shape:
            return self.forget()
        if self.stamp is None or not 0 < stamp-self.stamp <= cfg["ttl"]:
            self.seen[:] = 0
            if self.since is not None and not self.done:
                self.since = None
        self.stamp = stamp
        size = 2*self.NEAR+1
        bright = cv.erode(gray, np.ones((size, size), np.uint8)) >= self.dark
        bright &= gray >= self.level
        self.seen = np.where(bright, np.minimum(self.seen, 250)+1, 0).astype(np.uint8)
        self.gone |= self.seen >= self.FRAMES
        rest = self.core & ~self.gone
        left = np.count_nonzero(rest)/np.count_nonzero(self.core)
        pct = self.pct*left
        near = cv.dilate(rest.astype(np.uint8), np.ones((25, 25), np.uint8))
        picture = np.where(near, self.ink, 0).astype(np.uint8)
        if left > self.LEFT or pct > cfg["recover"]:
            return "FAULT", pct, picture
        if self.since is None:
            self.since, self.done = stamp, False
        if stamp-self.since < self.SETTLE:
            return "FAULT", pct, picture
        self.done = True
        if stamp-self.since > self.SETTLE+self.KEEP:
            return self.forget()
        return "NORMAL", pct, picture


def board(frame, mask, cfg, result):
    x, y, w, h = cfg["roi"]
    raw = frame.copy()
    box = (60, 220, 200)
    cv.rectangle(raw, (x, y), (x+w-1, y+h-1), box, 2)
    crop = frame[region(cfg)]
    overlay = crop.copy()
    if result["measured"]:
        tint = np.full_like(crop, (35, 165, 45))
        tint[mask != 0] = (0, 0, 255)
        overlay = cv.addWeighted(crop, .80, tint, .20, 0)
        overlay[mask != 0] = cv.addWeighted(crop, .27, tint, .73, 0)[mask != 0]
    out = np.full((680, 1120, 3), (27, 20, 14), np.uint8)
    def label(text, a, b, scale=.51, color=(234, 232, 217)):
        cv.putText(out, text, (a, b), cv.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv.LINE_AA)
    for i, (title, im) in enumerate(zip(
            ("01   ORIGINAL", "02   ROI", "03   MASK", "04   OVERLAY"),
            (raw, crop, cv.cvtColor(mask, cv.COLOR_GRAY2BGR), overlay))):
        a, b = 8+560*(i % 2), 60+290*(i//2)
        label(title, a, b, .46, box)
        k = min(544/im.shape[1], 258/im.shape[0])
        view = cv.resize(im, None, fx=k, fy=k, interpolation=cv.INTER_AREA)
        dy, dx = view.shape[:2]
        left = a+(544-dx)//2
        out[b+7:b+7+dy, left:left+dx] = view
    value = result.get("contamination", result.get("sample_pct"))
    amount = "--" if value is None else "%.3f%%" % value
    label("EQ-02    %s    %s    %s    %.1f FPS    %s" % (
        result["status"], result["reason"], amount, result["fps"], cfg["method"]), 10, 27, .67)
    label("Fault >= %.2f%%    Recover <= %.2f%%    Count %d/%d    Drop %d    Last: %s    Sensor: %s" %
          (cfg["fault"], cfg["recover"], result["count"], cfg["confirm"], cfg["drop"],
           result["last"] or "--", result["sensor"]), 10, 639)
    hint = "H: RESUME (manual hold)" if result["reason"] == "TOOL" else "H: hold tool"
    label("B ref  R ROI  S save  M mode  +/- drop  P pause  " + hint + "  Q quit", 10, 666)
    if "motion_pct" in result:
        label("Move %.2f%%   Still %.1f/%.1fs" % (result["motion_pct"],
              result["quiet_sec"], cfg["quiet_sec"]), 826, 26, .48, box)
    return out


def export(dest, frame, mask, view, cfg, result):
    dest.mkdir(parents=True, exist_ok=False)
    for name, data in (("original", frame), ("mask", mask), ("result", view)):
        write_png(dest / (name+".png"), data)
    (dest/"result.json").write_text(json.dumps(dict(result, config=cfg), indent=2,
                                               default=str), encoding="utf8")


def compare(paths, folder, cfg):
    if len(paths) < 2:
        raise ValueError("Provide clean baseline first, then other captures")
    ref = cv.cvtColor(read_png(paths[0]), cv.COLOR_BGR2GRAY)
    folder.mkdir(parents=True, exist_ok=False)
    with (folder/"measurements.csv").open("x", encoding="utf8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["file", "method", "reason", "pixels", "roi_pixels", "sample_pct"])
        for i, path in enumerate(paths):
            frame = read_png(path)
            for mode in ("direct", "aligned"):
                trial = dict(cfg, method=mode)
                pct, mask, reason = measure(ref, frame, trial)
                writer.writerow([path.parent.name + "/" + path.name, mode, reason, cv.countNonZero(mask) if pct is not None
                                 else "", mask.size, pct])
                print(i+1, mode, reason, pct)
                if mode == "aligned":
                    item = dict(status="SINGLE FRAME", reason=reason, measured=pct is not None,
                                sensor="UNCONFIRMED", last=None, count=0, fps=0, source=path.parent.name)
                    if pct is not None:
                        item["sample_pct"] = pct
                    export(folder/("%02d" % (i+1)), frame, mask, board(frame, mask, trial, item), trial, item)


def stream(inbox, stop):
    def put(value):
        try:
            inbox.get_nowait()
        except queue.Empty:
            pass
        inbox.put_nowait(value)
    try:
        from picamera2 import Picamera2
        cam = Picamera2()
        try:
            preview.configure(cam)
            cam.start()
            previous = None
            while not stop.is_set():
                frame, meta = preview.capture(cam, previous)
                previous = meta["SensorTimestamp"]
                put((frame, meta))
        finally:
            cam.close()
    except Exception as error:
        put(error)


@contextmanager
def indicators():
    from gpiozero import LED

    with ExitStack() as stack:
        lamps = {}
        for state, pin in (("FAULT", 17), ("NORMAL", 27)):
            lamp = stack.enter_context(LED(pin, initial_value=False))
            stack.callback(lamp.off)
            lamps[state] = lamp
        current = None

        def show(status):
            nonlocal current
            # INVALID (including TOOL and CHECK) holds the last confirmed indication.
            if status not in lamps or status == current:
                return
            if current:
                lamps[current].off()
            lamps[status].on()
            current = status

        yield show


def live(folder, cfg, remote=None, show_led=None):
    folder.mkdir(parents=True, exist_ok=True)
    settings = folder/"config.json"
    baseline = folder/"reference.png"
    ref = cv.cvtColor(read_png(baseline), cv.COLOR_BGR2GRAY) if baseline.exists() else None
    inbox = queue.Queue(maxsize=1)
    stop = threading.Event()
    worker = threading.Thread(target=stream, args=(inbox, stop), daemon=True)
    gate, eraser = Gate(), Eraser()
    frame = np.zeros((720, 1280, 3), np.uint8)
    paused = blocked = False
    fps = count = 0
    start = time.monotonic()
    cv.namedWindow(TITLE, cv.WINDOW_NORMAL | cv.WINDOW_KEEPRATIO)
    cv.resizeWindow(TITLE, 800, 485)
    metadata = result = view = None

    def perform(action, value=None):
        """One change from a key or the central display. Runs only in this loop."""
        nonlocal ref, blocked
        if action == "save":
            if metadata is None:
                return "NO FRAME"
            dest = folder/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
            export(dest, frame, mask, view, cfg, result)
            print("Saved", dest, flush=True)
            return "OK"
        if action == "reference":
            if metadata is None or blocked:
                return "TOOL" if blocked else "NO FRAME"
            gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
            if (time.clock_gettime(time.CLOCK_BOOTTIME)-metadata["SensorTimestamp"]/1e9
                    > cfg["ttl"] or measure(gray, frame, cfg)[0] is None):
                print("Reference rejected: check lighting and framing")
                return "BAD REFERENCE"
            write_png(folder/"pending.png", frame)
            if baseline.exists():
                (folder/"reference-previous.png").write_bytes(baseline.read_bytes())
            (folder/"pending.png").replace(baseline)
            ref = gray
            eraser.forget()
            print("Reference saved", baseline, flush=True)
        elif action == "hold" and type(value) is bool:
            blocked = value
        elif action == "drop" and type(value) is int and 5 <= value <= 200:
            cfg["drop"] = value
        elif action == "method" and value in ("aligned", "direct"):
            cfg["method"] = value
        elif (action == "roi" and isinstance(value, list) and len(value) == 4
              and all(type(v) is int for v in value)):
            try:
                region(dict(cfg, roi=value))
            except ValueError:
                return "BAD VALUE"
            cfg["roi"] = value
            eraser.forget()
        else:
            return "BAD VALUE"
        gate.reset()
        (folder/"pending.json").write_text(json.dumps(cfg, indent=2), encoding="utf8")
        (folder/"pending.json").replace(settings)
        return "OK"

    worker.start()
    try:
        while True:
            pct = live_pct = None
            mask = np.zeros(frame[region(cfg)].shape[:2], np.uint8)
            valid = False
            metadata = None
            if paused:
                reason = "PAUSED"
            else:
                try:
                    item = inbox.get(timeout=cfg["ttl"])
                except queue.Empty:
                    item = None
                if isinstance(item, Exception):
                    gate.reset()
                    print("INVALID camera, last confirmed:", gate.last, item, flush=True)
                    raise SystemExit(1)  # The autostart service tries again.
                if item is None:
                    reason = "NO FRAME"
                else:
                    frame, metadata = item
                    count += 1
                    elapsed = time.monotonic() - start
                    if elapsed >= 1:
                        fps = count/elapsed
                        count, start = 0, time.monotonic()
                    if blocked:
                        reason = "TOOL"
                    elif ref is None:
                        reason = "PRESS B ON CLEAN PET"
                    else:
                        pct, mask, reason = measure(ref, frame, cfg)
                        valid, reason = gate.update(
                            pct, reason, metadata["SensorTimestamp"]/1e9,
                            time.clock_gettime(time.CLOCK_BOOTTIME),
                            zlib.crc32(np.ascontiguousarray(frame[region(cfg)])), cfg, frame, mask)
                        # Unconfirmed values go only to the live graph, never to a verdict.
                        live_pct = None if reason in ("STALE", "REPLAY", "FROZEN") else pct
                        if reason in ("STALE", "REPLAY", "FROZEN", "MOTION", "MARK MOVING", "SETTLING"):
                            mask.fill(0)
                            pct = None
                        gray = cv.cvtColor(frame[region(cfg)], cv.COLOR_BGR2GRAY)
                        if valid and reason == "OK":
                            if gate.last == "FAULT":
                                eraser.remember(gray, mask, pct)
                            else:
                                eraser.forget()
                        else:
                            known = eraser.check(gray, reason, metadata["SensorTimestamp"]/1e9, cfg)
                            if known:
                                gate.last, pct, mask = known
                                live_pct, valid, reason = pct, True, "OK"
            if metadata is None or blocked or ref is None:
                gate.reset()
            result = dict(status=gate.last if valid else "INVALID", reason=reason,
                          sensor="VALID" if valid else "INVALID", sensor_valid=valid,
                          last=gate.last, measured=pct is not None, count=gate.count,
                          fps=fps if metadata else 0, reference=ref is not None,
                          camera=metadata, motion_pct=gate.guard.motion,
                          local_pct=gate.guard.local, quiet_sec=gate.guard.quiet)
            if show_led:
                show_led(result["status"])
            if valid:
                result["contamination"] = pct
            elif pct is not None:
                result["sample_pct"] = pct
            if remote and metadata is not None:
                saved = baseline.stat().st_mtime if ref is not None and baseline.exists() else None
                setup = {key: cfg[key] for key in ("roi", "drop", "method", "fault", "recover")}
                setup.update(hold=blocked, reference=saved and datetime.fromtimestamp(saved).strftime("%m-%d %H:%M"))
                remote.put(frame, mask, cfg, dict(result, live_pct=live_pct),
                           metadata["SensorTimestamp"]/1e9, setup)
            view = board(frame, mask, cfg, result)
            if remote:
                remote.serve(perform)
            cv.imshow(TITLE, view)
            key = cv.waitKey(30 if paused else 1) & 255
            if key in (27, ord("q"), ord("Q")):
                break
            ch = chr(key).lower()
            if ch == "p":
                paused = not paused
                gate.reset()
            elif ch == "s":
                perform("save")
            elif ch == "h":
                perform("hold", not blocked)
            elif ch == "b":
                perform("reference")
            elif ch == "r" and metadata is not None:
                cv.namedWindow("ROI", cv.WINDOW_NORMAL)
                cv.resizeWindow("ROI", 800, 450)
                rect = list(map(int, cv.selectROI("ROI", frame, showCrosshair=True)))
                cv.destroyWindow("ROI")
                perform("roi", rect)
            elif ch == "m":
                perform("method", "direct" if cfg["method"] == "aligned" else "aligned")
            elif ch in "+=-":
                perform("drop", max(5, min(200, cfg["drop"] + (-5 if ch == "-" else 5))))
    finally:
        stop.set()
        worker.join(timeout=2)
        cv.destroyAllWindows()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--compare", nargs="+", type=Path, help="ordered PNGs, first is clean")
    mode.add_argument("--led", action="store_true", help="show confirmed verdict on BCM17 red / BCM27 green")
    mode.add_argument("--led-test", action="store_true", help="test red then green without camera")
    ap.add_argument("--out", type=Path, default=Path.home()/"eq02-bench")
    ap.add_argument("--stream", type=int, metavar="PORT", help="show live frames on the central display")
    ap.add_argument("--allow", nargs="+", default=["172.20.10.3"], help="viewer IPs for --stream")
    args = ap.parse_args()
    if args.led_test:
        with indicators() as show:
            for state in ("FAULT", "NORMAL"):
                print("LED test", state, flush=True)
                show(state)
                time.sleep(2)
        return
    cfg = DEFAULT.copy()
    if args.compare:
        compare(args.compare, args.out, cfg)
        return
    settings = args.out/"config.json"
    if settings.exists():
        saved = json.loads(settings.read_text(encoding="utf8"))
        if (saved.get("quiet_sec"), saved.get("local_pct")) == (1.2, 4.0):
            # The former defaults, stored by any settings change. A shorter wait needs the finer motion limit.
            del saved["quiet_sec"], saved["local_pct"]
        cfg.update(saved)
    region(cfg)
    if not (0 <= cfg["recover"] < cfg["fault"] <= 100 and cfg["method"] in ("direct", "aligned")
            and 0 < cfg["drop"] < 255 and type(cfg["confirm"]) is int
            and cfg["confirm"] > 0 and 0 < cfg["ttl"] <= 5
            and 0 < cfg["quiet_sec"] <= 5 and 0 < cfg["motion_drop"] < 255
            and 0 < cfg["motion_pct"] < 100 and 0 < cfg["local_pct"] < 100
            and 0 < cfg["min_iou"] <= 1
            and (cfg["center"] is None or isinstance(cfg["center"], list) and len(cfg["center"]) == 4
                 and all(type(v) is int for v in cfg["center"]))
            and 0 < cfg["block_pct"] <= 100):
        ap.error("invalid configuration")
    if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        ap.error("Run live mode in the Pi desktop terminal")
    remote = None
    if args.stream:
        if __package__:
            from . import eq02_stream
        else:
            import eq02_stream
        remote = eq02_stream.Stream(args.stream, args.allow, reference=args.out/"reference.png")
        print("Streaming on port", args.stream, "to", *args.allow, flush=True)
    try:
        with ExitStack() as stack:
            show = stack.enter_context(indicators()) if args.led else None
            live(args.out, cfg, remote, show)
    finally:
        if remote:
            remote.close()


if __name__ == "__main__":
    main()
