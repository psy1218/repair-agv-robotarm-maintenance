"""All sources yield (uint8 gray/BGR, acquisition time in seconds, known obstruction)."""
from pathlib import Path
import time

import cv2
import numpy as np


def load(path):
    data = np.fromfile(path, dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if image is None:
        raise ValueError(f"unreadable image: {path}")
    return image


def saved(folder):
    # Explicit replay clock. These timestamps never claim live sensor freshness.
    paths = sorted(p for p in Path(folder).iterdir()
                   if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"))
    if not paths:
        raise ValueError("no images")
    for path in paths:
        yield load(path), time.perf_counter(), False


def mock_reference():
    return np.full((240, 280, 3), 190, np.uint8)


def synthetic(width, seed, shift=0):
    """Example ROI 160 x 160. A mark of width 32 occupies 20 percent."""
    frame = mock_reference().astype(np.int16) + shift
    if width:
        cv2.rectangle(frame, (80, 40), (79 + width, 199), (30, 30, 30), -1)
    noise = np.random.default_rng(seed).integers(-2, 3, frame.shape[:2], dtype=np.int16)
    return np.clip(frame + noise[:, :, None], 0, 255).astype(np.uint8)


def mock():
    seed = 0
    while True:
        for width, blocked in ((0, False), (32, False), (96, True), (32, False), (10, False), (0, False)):
            for _ in range(10):
                seed += 1
                yield synthetic(width, seed), time.perf_counter(), blocked


def camera(size, controls, factory=None):
    """Optional Pi-only source. The caller must explicitly request camera access."""
    if factory is None:
        from picamera2 import Picamera2
        factory = Picamera2
    cam = factory()
    try:
        cfg = cam.create_video_configuration(main={"size": tuple(size), "format": "RGB888"},
                                             controls=controls, queue=False)
        cam.configure(cfg)
        cam.start()
        for _ in range(10):
            cam.capture_metadata()
        while True:
            req = cam.capture_request()
            try:
                # RGB888 in Picamera2 has B,G,R byte order. Copy before releasing the buffer.
                frame = req.make_array("main").copy()
                captured = req.get_metadata()["SensorTimestamp"] / 1e9
            finally:
                req.release()
            yield frame, captured, False
    finally:
        cam.close()
