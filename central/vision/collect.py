"""Local Pi bench recordings only. Never opens MQTT or writes to a pre-existing folder."""
import argparse
import json
from pathlib import Path
import time

import cv2

from central.vision.inputs import camera


def record(stream, folder, count, ttl, clock, interval=0.25):
    folder.mkdir(parents=True, exist_ok=False)
    previous = None
    with (folder / "timestamps.csv").open("x", encoding="ascii") as log:
        log.write("file,sensor_s,age_s\n")
        for i in range(count):
            frame, captured, _ = next(stream)
            age = clock() - captured
            if not 0 <= age <= ttl or (previous is not None and captured <= previous):
                raise ValueError("stale or repeated capture timestamp")
            previous = captured
            name = f"{i:04d}.png"
            ok, encoded = cv2.imencode(".png", frame)
            if not ok:
                raise ValueError("PNG encoding failed")
            with (folder / name).open("xb") as output:
                output.write(encoded.tobytes())
            log.write(f"{name},{captured:.9f},{age:.6f}\n")
            if i + 1 < count:
                time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--picamera2", action="store_true", required=True)
    parser.add_argument("config", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--size", type=int, nargs=2, default=(1280, 720))
    args = parser.parse_args()
    if args.count < 1 or min(args.size) < 1:
        parser.error("count and dimensions must be positive")
    cfg = json.loads(args.config.read_text(encoding="utf8"))
    stream = camera(args.size, cfg.get("controls", {}))
    try:
        record(stream, args.folder, args.count, cfg["ttl_sec"],
               lambda: time.clock_gettime(time.CLOCK_BOOTTIME))
    finally:
        stream.close()


if __name__ == "__main__":
    main()
