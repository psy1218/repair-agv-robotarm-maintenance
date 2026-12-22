"""Capture a candidate pose using only JETANK SCS feedback reads."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from agv.drivers.arm.hardware import HardwareDriver, JOINTS


def observe(device, ids):
    # Validate mapping before even importing serial. Never import TTLServo.
    session = SimpleNamespace()
    driver = HardwareDriver(session, ids)
    from agv.vendor.SCSCtrl import scservo_sdk as sdk

    port = sdk.PortHandler(device)
    # JETANK TTLServo.py SCS profile, not a generic STS/SMS profile.
    session.portHandler = port
    session.packetHandler = sdk.PacketHandler(1)
    session.ADDR_SCS_PRESENT_POSITION = 56
    session.COMM_SUCCESS = sdk.COMM_SUCCESS
    session.SCS_LOWORD = sdk.SCS_LOWORD
    session.SCS_HIWORD = sdk.SCS_HIWORD
    session.SCS_TOHOST = sdk.SCS_TOHOST
    try:
        if not port.setBaudRate(1000000):
            raise IOError("SCS port unavailable")
        frames = []
        for _ in range(3):
            if frames:
                time.sleep(.1)
            frame = driver.read_joints()
            if any(speed != 0 for _, speed in frame.values()):
                raise ValueError("nonzero speed feedback")
            if frames and frame != frames[0]:
                raise ValueError("position changed during capture")
            frames.append(frame)
        return {joint: frames[0][joint][0] for joint in JOINTS}
    finally:
        if port.is_open:
            port.closePort()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--read-scs", action="store_true", required=True,
                        help="send feedback requests only, SCS 1000000 baud")
    parser.add_argument("--port", required=True)
    parser.add_argument("--ids", type=int, nargs=4, metavar=JOINTS, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    ids = dict(zip(JOINTS, args.ids))
    try:
        if Path(args.output).exists():
            raise FileExistsError(args.output)
        positions = observe(args.port, ids)
        record = dict(label=args.label, ids=ids, positions=positions,
                      captured_at=datetime.now(timezone.utc).isoformat(),
                      port=args.port, calibrated=False, samples=3)
        with open(args.output, "x", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    except (ImportError, OSError, ValueError, IndexError) as exc:
        parser.error(str(exc))
    print("Unverified candidate saved:", args.output)


if __name__ == "__main__":
    main()
