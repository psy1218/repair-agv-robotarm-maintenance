"""Local E202 observation only. No MQTT, task or actuator imports."""
from collections import deque
from dataclasses import dataclass
import math
import zlib

import cv2
import numpy as np


@dataclass(frozen=True)
class Observation:
    state: str
    reason: str
    dark_pct: float = None
    mean_change: float = None
    light_shift: float = None

    @property
    def valid(self):
        return self.state in ("NORMAL", "FAULT")


def gray(image):
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8 or not image.size:
        raise ValueError("expected uint8 image")
    if image.ndim == 2:
        return image
    if image.ndim == 3 and image.shape[2] == 3:
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    raise ValueError("expected gray or BGR")


class Analyzer:
    def __init__(self, reference, config):
        self.cfg = c = dict(config)
        ref = gray(reference)
        self.shape = ref.shape
        x, y, w, h = c["roi"]
        m = c["margin"]
        if not all(type(n) is int and n > 0 for n in (x, y, w, h, m, c["confirm"])):
            raise ValueError("ROI, margin and confirmation count must be positive integers")
        if x < m or y < m or x + w + m > ref.shape[1] or y + h + m > ref.shape[0]:
            raise ValueError("ROI plus guard border outside image")
        if not (0 <= c["recover_pct"] < c["fault_pct"] < c["max_dark_pct"] < 100
                and 0 < c["max_bright_pct"] < 100 and 0 < c["max_border_change_pct"] < 100
                and 0 < c["pixel_drop"] < 255 and 0 < c["max_light_shift"] < 255
                and math.isfinite(c["ttl_sec"]) and c["ttl_sec"] > 0):
            raise ValueError("invalid thresholds")
        self.crop = np.s_[y-m:y+h+m, x-m:x+w+m]
        self.inside = np.s_[m:-m, m:-m]
        self.ref = ref[self.crop].astype(np.int16)
        self.border = np.ones(self.ref.shape, bool)
        self.border[self.inside] = False
        if np.percentile(self.ref, 5) <= c["pixel_drop"] or np.percentile(self.ref, 95) >= 250:
            raise ValueError("reference too dark or clipped")
        self.last_time = self.confirmed = None
        self.recent = deque(maxlen=8)
        self.reset_count()

    def reset_count(self):
        self.candidate = None
        self.count = 0

    def invalid(self, reason, *metrics):
        self.reset_count()
        self.confirmed = None
        return Observation("INVALID", reason, *metrics)

    def observe(self, image, captured, now, blocked=False):
        c = self.cfg
        if image is None:
            return self.invalid("NO_FRAME")
        if not math.isfinite(captured) or not 0 <= now - captured <= c["ttl_sec"]:
            return self.invalid("STALE")
        if self.last_time is not None:
            if captured <= self.last_time:
                return self.invalid("REPLAY")
            if captured - self.last_time > c["ttl_sec"]:
                self.reset_count()
                self.confirmed = None
        self.last_time = captured
        try:
            frame = gray(image)
        except ValueError:
            return self.invalid("FORMAT")
        if frame.shape != self.shape:
            return self.invalid("SIZE")
        patch = frame[self.crop]
        if blocked:
            return self.invalid("TOOL")
        # Exact repeated pixels are suspicious even if a reader assigned a new time.
        checksum = zlib.crc32(np.ascontiguousarray(patch))
        if checksum in self.recent:
            return self.invalid("FROZEN" if checksum == self.recent[-1] else "REPLAY")
        self.recent.append(checksum)

        # Estimate a uniform exposure offset from the fixed surround, never from the mark.
        diff = self.ref - patch
        offset = float(np.median(diff[self.border]))
        if abs(offset) > c["max_light_shift"]:
            return self.invalid("LIGHT", None, None, -offset)
        delta = diff.astype(np.float32) - offset
        threshold = c["pixel_drop"]
        if 100 * np.mean(np.abs(delta[self.border]) >= threshold) > c["max_border_change_pct"]:
            return self.invalid("BORDER")
        roi = delta[self.inside]
        dark = 100 * cv2.countNonZero((roi >= threshold).astype(np.uint8)) / roi.size
        metrics = (dark, float(np.abs(roi).mean()), -offset)
        if dark >= c["max_dark_pct"] or 100 * np.mean(roi <= -threshold) >= c["max_bright_pct"]:
            return self.invalid("OCCLUSION", *metrics)

        if dark >= c["fault_pct"]:
            target = "FAULT"
        elif dark <= c["recover_pct"]:
            target = "NORMAL"
        else:
            self.reset_count()
            return Observation(self.confirmed or "INVALID", "BAND", *metrics)
        if self.candidate != target:
            self.candidate, self.count = target, 0
        self.count += 1
        if self.count < c["confirm"]:
            return Observation("INVALID", f"CHECK {self.count}/{c['confirm']}", *metrics)
        self.confirmed = target
        return Observation(target, "OK", *metrics)
