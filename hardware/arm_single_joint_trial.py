"""Manual one-joint SCS trial. Never used by the automatic ArmController.

No module-level serial import or port access. The caller must explicitly opt in.
"""
import argparse
import os
import time


def claim_trial(servo_id, directory=None):
    """Consume one manual trial for this extracted copy before any servo write."""
    if directory is None:
        directory = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(directory, ".single_joint_id_{}.used".format(servo_id))
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise RuntimeError("one-shot trial already used for ID {}; stop for review".format(servo_id))
    else:
        os.close(descriptor)


def trial(sdk, port, servo_id, direction, delta, speed, expected_start, claim):
    if servo_id not in (1, 2, 3, 4):
        raise ValueError("arm servo ID 1..4 required")
    if direction not in (-1, 1) or type(delta) is not int or not 1 <= delta <= 20:
        raise ValueError("single step must be 1..20 raw counts")
    if type(speed) is not int or not 1 <= speed <= 150:
        raise ValueError("speed must be 1..150, never zero")
    if type(expected_start) is not int or not 0 <= expected_start <= 1023:
        raise ValueError("an observed raw start position is required")

    packet = sdk.PacketHandler(1)

    def read():
        raw, comm, error = packet.read4ByteTxRx(port, servo_id, 56)
        if comm != sdk.COMM_SUCCESS or error != 0:
            raise IOError("feedback communication failed")
        return sdk.SCS_LOWORD(raw), sdk.SCS_TOHOST(sdk.SCS_HIWORD(raw), 15)

    before = []
    for index in range(3):
        if index:
            time.sleep(0.1)
        before.append(read())
    positions = [item[0] for item in before]
    if any(item[1] != 0 for item in before) or max(positions) - min(positions) > 1:
        raise ValueError("feedback not stable enough for trial")
    current = positions[-1]
    if abs(current - expected_start) > 1:
        raise ValueError("start position differs from observed baseline; no command sent")
    goal = current + direction * delta
    if not 0 <= goal <= 1023:
        raise ValueError("goal outside device raw range")

    # A claimed trial is never automatically rearmed, even on ambiguous writes.
    claim()
    # Speed write comes first. A failed or ambiguous goal write is never retried.
    for address, value in ((46, speed), (42, goal)):
        comm, error = packet.write2ByteTxRx(port, servo_id, address, value)
        if comm != sdk.COMM_SUCCESS or error != 0:
            raise IOError("servo write response failed at address {}".format(address))

    def wait_at(target, tolerance, minimum_movement_from=None):
        feedback = []
        settled = 0
        for index in range(20):
            time.sleep(0.1)
            feedback.append(read())
            moved = (minimum_movement_from is None or
                     abs(feedback[-1][0] - minimum_movement_from) >= max(3, delta // 2))
            if moved and abs(feedback[-1][0] - target) <= tolerance and feedback[-1][1] == 0:
                settled += 1
            else:
                settled = 0
            if settled >= 3:
                break
        return feedback, settled >= 3

    outbound, reached = wait_at(goal, 4, current)
    record = dict(servo_id=servo_id, before=before, goal=goal,
                  outbound=outbound, reached=reached, restored=False)
    if not reached:
        return record
    # Return only after the short outbound motion was positively observed.
    comm, error = packet.write2ByteTxRx(port, servo_id, 42, current)
    if comm != sdk.COMM_SUCCESS or error != 0:
        raise IOError("return write response failed")
    inbound, restored = wait_at(current, 1)
    record.update(inbound=inbound, restored=restored)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--port", required=True)
    parser.add_argument("--id", type=int, required=True)
    parser.add_argument("--direction", choices=("plus", "minus"), required=True)
    parser.add_argument("--delta", type=int, required=True)
    parser.add_argument("--speed", type=int, required=True)
    parser.add_argument("--expected-start", type=int, required=True,
                        help="raw position recorded before any movement")
    parser.add_argument("--execute-one-joint", action="store_true", required=True)
    args = parser.parse_args(argv)
    # Validate all arguments before opening the port.
    if (args.id not in (1, 2, 3, 4) or not 1 <= args.delta <= 20 or
            not 1 <= args.speed <= 150 or not 0 <= args.expected_start <= 1023):
        parser.error("ID, delta, or speed outside trial bounds")

    from agv.vendor.SCSCtrl import scservo_sdk as sdk
    port = sdk.PortHandler(args.port)
    try:
        if not port.setBaudRate(1000000):
            raise IOError("UART open failed")
        result = trial(sdk, port, args.id,
                       1 if args.direction == "plus" else -1,
                       args.delta, args.speed, args.expected_start,
                       lambda: claim_trial(args.id))
        print(result)
        if not result["restored"]:
            raise RuntimeError("initial position not verified, use physical power switch")
    finally:
        if port.is_open:
            port.closePort()


if __name__ == "__main__":
    main()
