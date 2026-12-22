"""EQ-02 camera bench. Local only, no MQTT or actuator control."""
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
from datetime import datetime, timezone

import cv2 as cv
import numpy as np

if __package__:
    from . import eq02_preview as preview
else:
    import eq02_preview as preview


# Trial values for the 1280x720 PET captures. Not production calibration.
DEFAULT = dict(roi=[280, 25, 760, 670], drop=35, fault=2.0, recover=0.5,
               confirm=3, method="aligned", ttl=1.0, quiet_sec=1.2,
               motion_drop=16, motion_pct=0.20, local_pct=4.0, min_iou=0.70, block_pct=70)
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
    aligned = ref
    if cfg["method"] == "aligned":
        points = cv.goodFeaturesToTrack(ref, 160, .01, 15)
        if points is None or len(points) < 12:
            return None, empty, "NO ANCHORS"
        tracked, ok, _ = cv.calcOpticalFlowPyrLK(ref, current, points, None)
        keep = ok.ravel() == 1
        if keep.sum() < 12:
            return None, empty, "TRACK LOST"
        transform, inliers = cv.estimateAffinePartial2D(points[keep], tracked[keep])
        if transform is None or inliers.sum() < max(12, len(points)*.30):
            return None, empty, "UNSTABLE"
        if (not np.isfinite(transform).all() or
                np.max(np.abs(transform[:, 2])) > 32 or
                abs(transform[0, 0]-1) > .025 or abs(transform[1, 0]) > .025):
            return None, empty, "SHIFT"
        aligned = cv.warpAffine(ref, transform, preview.SIZE)
        if np.any(cv.warpAffine(np.full_like(ref, 255), transform, preview.SIZE)[roi] < 255):
            return None, empty, "ROI CLIPPED"
    delta = aligned[roi].astype(np.int16) - patch
    offset = int(np.median(delta))
    if abs(offset) > 30:
        return None, empty, "LIGHT"
    delta -= offset
    drop = cfg["drop"]
    if np.mean(delta <= -drop) > .08 or np.mean(np.abs(delta) >= 25) > .30:
        return None, empty, "SCENE CHANGE"
    # A parked object can be brighter OR darker than the clean scene.
    # Test dense local change against the fixed baseline even after motion stops.
    changed = cv.inRange(np.abs(delta), 25, 255)
    side = min(80, *changed.shape)
    density = cv.blur(changed, (side, side), borderType=cv.BORDER_CONSTANT)
    if int(density.max()) * 100 >= cfg["block_pct"] * 255:
        return None, empty, "BACKGROUND"
    mask = cv.inRange(delta, drop, 255)
    if cfg["method"] == "aligned":
        mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # Broad foreground can be a tool or hand. Do not infer recovery.
    if cv.countNonZero(cv.erode(mask, np.ones((45, 45), np.uint8))):
        return None, empty, "OBSTRUCTION"
    return 100.0 * cv.countNonZero(mask) / mask.size, mask, "OK"


class SceneGuard:
    """Compare against a fixed start of the quiet interval, not just adjacent frames."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.anchor = self.mark = self.previous = None
        self.started = self.stamp = None
        self.motion = self.local = self.quiet = 0.0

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
        diff = cv.max(cv.absdiff(gray, self.anchor), cv.absdiff(gray, self.previous))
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


def live(folder, cfg):
    folder.mkdir(parents=True, exist_ok=True)
    settings = folder/"config.json"
    baseline = folder/"reference.png"
    ref = cv.cvtColor(read_png(baseline), cv.COLOR_BGR2GRAY) if baseline.exists() else None
    inbox = queue.Queue(maxsize=1)
    stop = threading.Event()
    worker = threading.Thread(target=stream, args=(inbox, stop), daemon=True)
    gate = Gate()
    frame = np.zeros((720, 1280, 3), np.uint8)
    paused = blocked = False
    fps = count = 0
    start = time.monotonic()
    cv.namedWindow(TITLE, cv.WINDOW_NORMAL | cv.WINDOW_KEEPRATIO)
    cv.resizeWindow(TITLE, 800, 485)
    worker.start()
    try:
        while True:
            pct = None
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
                    return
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
                        if reason in ("STALE", "REPLAY", "FROZEN", "MOTION", "MARK MOVING", "SETTLING"):
                            mask.fill(0)
                            pct = None
            if metadata is None or blocked or ref is None:
                gate.reset()
            result = dict(status=gate.last if valid else "INVALID", reason=reason,
                          sensor="VALID" if valid else "INVALID", sensor_valid=valid,
                          last=gate.last, measured=pct is not None, count=gate.count,
                          fps=fps if metadata else 0, reference=ref is not None,
                          camera=metadata, motion_pct=gate.guard.motion,
                          local_pct=gate.guard.local, quiet_sec=gate.guard.quiet)
            if valid:
                result["contamination"] = pct
            elif pct is not None:
                result["sample_pct"] = pct
            view = board(frame, mask, cfg, result)
            cv.imshow(TITLE, view)
            key = cv.waitKey(30 if paused else 1) & 255
            if key in (27, ord("q"), ord("Q")):
                break
            ch = chr(key).lower()
            if ch == "s" and metadata is not None:
                dest = folder/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
                export(dest, frame, mask, view, cfg, result)
                print("Saved", dest, flush=True)
                continue
            if ch == "p":
                paused = not paused
            elif ch == "h":
                blocked = not blocked
            elif ch == "b" and metadata is not None and not blocked:
                gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
                if (time.clock_gettime(time.CLOCK_BOOTTIME)-metadata["SensorTimestamp"]/1e9
                        > cfg["ttl"] or measure(gray, frame, cfg)[0] is None):
                    print("Reference rejected: check lighting and framing")
                    continue
                write_png(folder/"pending.png", frame)
                (folder/"pending.png").replace(baseline)
                ref = gray
                print("Reference saved", baseline, flush=True)
            elif ch == "r" and metadata is not None:
                cv.namedWindow("ROI", cv.WINDOW_NORMAL)
                cv.resizeWindow("ROI", 800, 450)
                rect = list(map(int, cv.selectROI("ROI", frame, showCrosshair=True)))
                cv.destroyWindow("ROI")
                if min(rect[2:]) < 32:
                    continue
                cfg["roi"] = rect
            elif ch == "m":
                cfg["method"] = "direct" if cfg["method"] == "aligned" else "aligned"
            elif ch in "+=-":
                cfg["drop"] = max(5, min(200, cfg["drop"] + (-5 if ch == "-" else 5)))
            else:
                continue
            gate.reset()
            (folder/"pending.json").write_text(json.dumps(cfg, indent=2), encoding="utf8")
            (folder/"pending.json").replace(settings)
    finally:
        stop.set()
        worker.join(timeout=2)
        cv.destroyAllWindows()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--compare", nargs="+", type=Path, help="ordered PNGs, first is clean")
    ap.add_argument("--out", type=Path, default=Path.home()/"eq02-bench")
    args = ap.parse_args()
    cfg = DEFAULT.copy()
    if args.compare:
        compare(args.compare, args.out, cfg)
        return
    settings = args.out/"config.json"
    if settings.exists():
        cfg.update(json.loads(settings.read_text(encoding="utf8")))
    region(cfg)
    if not (0 <= cfg["recover"] < cfg["fault"] <= 100 and cfg["method"] in ("direct", "aligned")
            and 0 < cfg["drop"] < 255 and type(cfg["confirm"]) is int
            and cfg["confirm"] > 0 and 0 < cfg["ttl"] <= 5
            and 0 < cfg["quiet_sec"] <= 5 and 0 < cfg["motion_drop"] < 255
            and 0 < cfg["motion_pct"] < 100 and 0 < cfg["local_pct"] < 100
            and 0 < cfg["min_iou"] <= 1
            and 0 < cfg["block_pct"] <= 100):
        ap.error("invalid configuration")
    if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        ap.error("Run live mode in the Pi desktop terminal")
    live(args.out, cfg)


if __name__ == "__main__":
    main()
