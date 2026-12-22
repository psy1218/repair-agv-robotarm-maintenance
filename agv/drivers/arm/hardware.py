"""Read-only adapter for an explicitly supplied SDK session.

Never import TTLServo here. Its module body opens the serial port.
"""
JOINTS = ("base", "shoulder", "elbow", "gripper")


class HardwareDriver:
    def __init__(self, ttl, ids):
        if (set(ids) != set(JOINTS) or
                any(type(i) is not int for i in ids.values()) or
                set(ids.values()) != {1, 2, 3, 4}):
            raise ValueError("verify arm IDs, exclude camera")
        self.ttl = ttl
        self.ids = dict(ids)

    def read_joints(self):
        sdk = self.ttl
        readings = {}
        for joint in JOINTS:
            raw, result, error = sdk.packetHandler.read4ByteTxRx(
                sdk.portHandler, self.ids[joint], sdk.ADDR_SCS_PRESENT_POSITION)
            if (result != sdk.COMM_SUCCESS or error != 0
                    or type(raw) is not int or not 0 <= raw <= 0xffffffff):
                raise IOError("servo feedback failed: " + joint)
            readings[joint] = (sdk.SCS_LOWORD(raw),
                               sdk.SCS_TOHOST(sdk.SCS_HIWORD(raw), 15))
        return readings

    def command(self, pose):
        raise RuntimeError("REAL motion disabled pending calibration and stop tests")
