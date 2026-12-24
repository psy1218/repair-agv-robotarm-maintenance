"""EQ-02 optical bench. No MQTT, GPIO, or equipment state changes."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time

import cv2


TITLE = "RE:PAIR | EQ-02"
SIZE = (1280, 720)
UPSIDE_DOWN = True  # The camera hangs upside down since 12-23 evening. False when it is mounted upright again.
FIELDS = ("SensorTimestamp", "ExposureTime", "AnalogueGain", "ColourGains",
          "LensPosition", "AfState", "FrameDuration", "ScalerCrop")


def configure(cam):
    config = cam.create_video_configuration(
        main={"size": SIZE, "format": "RGB888"}, queue=False)
    cam.configure(config)
    controls = cam.camera_controls
    for key in ("AfMode", "AfTrigger", "LensPosition", "AeEnable", "ExposureTime",
                "AnalogueGain", "AwbEnable", "ColourGains", "FrameDurationLimits"):
        print(key, controls.get(key, "not advertised"))
    limits = controls.get("FrameDurationLimits")
    if limits and limits[0] <= 33333 <= limits[1]:
        cam.set_controls({"FrameDurationLimits": (33333, 33333)})
        print("Requested ~30 fps")
    else:
        print("Using camera default frame rate")


def capture(cam, previous):
    request = cam.capture_request()
    try:
        # As in central.vision.inputs, take both from the same request.
        metadata = request.get_metadata()
        stamp = metadata["SensorTimestamp"]
        if previous is not None and stamp <= previous:
            raise RuntimeError("Repeated or out-of-order camera timestamp")
        # Picamera2 RGB888 arrays are in OpenCV BGR order.
        image = request.make_array("main")
        # A half turn, not a mirror: left and right stay true.
        return (image[::-1, ::-1] if UPSIDE_DOWN else image).copy(), metadata
    finally:
        request.release()


def save(folder, image, metadata, fps, position):
    now = datetime.now(timezone.utc)
    dest = folder / now.strftime("%Y%m%dT%H%M%S_%fZ")
    dest.mkdir(parents=True, exist_ok=False)
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("Could not encode original image")
    (dest / "original.png").write_bytes(buf.tobytes())
    info = {k: metadata[k] for k in FIELDS if k in metadata}
    info.update(saved_utc=now.isoformat(), preview_fps=round(fps, 2),
                bridge_mm=position, image_size=list(image.shape[1::-1]))
    (dest / "metadata.json").write_text(json.dumps(info, indent=2, default=str),
                                        encoding="utf8")
    print("Saved", dest, flush=True)
    return dest


def display(image, metadata, fps, saved):
    view = image.copy()
    cv2.rectangle(view, (0, 0), (view.shape[1], 46), (38, 31, 20), -1)
    text = "EQ-02   PREVIEW   {:.1f} FPS    Lens {}    Exposure {} us".format(
        fps, metadata.get("LensPosition", "-"), metadata.get("ExposureTime", "-"))
    cv2.putText(view, text, (12, 30), cv2.FONT_HERSHEY_SIMPLEX,
                .68, (222, 245, 255), 1, cv2.LINE_AA)
    cv2.putText(view, "SAVED" if saved else "S: save PNG    Q: quit",
                (980, 30), cv2.FONT_HERSHEY_SIMPLEX, .65, (160, 240, 120), 2)
    return view


def run(cam, args):
    configure(cam)
    if args.info:
        return
    cam.start()
    for _ in range(10):
        cam.capture_metadata()
    if not args.once:
        cv2.namedWindow(TITLE, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
        cv2.resizeWindow(TITLE, 960, 540)
    previous = None
    fps = saved_until = 0.0
    start = time.monotonic()
    count = 0
    while True:
        image, metadata = capture(cam, previous)
        previous = metadata["SensorTimestamp"]
        now = time.monotonic()
        count += 1
        if now - start >= 1:
            fps = count / (now - start)
            count, start = 0, now
        if args.once:
            save(args.out, image, metadata, fps, args.bridge)
            return
        cv2.imshow(TITLE, display(image, metadata, fps, now < saved_until))
        key = cv2.waitKey(1) & 255
        if key in (27, ord("q"), ord("Q")):
            return
        if key in (ord("s"), ord("S")):
            save(args.out, image, metadata, fps, args.bridge)
            saved_until = time.monotonic() + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--info", action="store_true", help="print supported controls and exit")
    mode.add_argument("--once", action="store_true", help="save one image without a display")
    parser.add_argument("--bridge", type=int, choices=(55, 65, 75),
                        help="nominal bracket position, not lens distance")
    parser.add_argument("--out", type=Path, default=Path.home() / "eq02-captures")
    args = parser.parse_args()
    gui = not (args.info or args.once)
    if gui and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        parser.error("Use the Pi desktop terminal for preview or --once over SSH")
    from picamera2 import Picamera2
    cam = Picamera2()
    try:
        run(cam, args)
    finally:
        cam.close()
        if gui:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
