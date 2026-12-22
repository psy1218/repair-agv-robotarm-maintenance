from agv.drivers.arm.hardware import JOINTS
from agv.tasks.cleaning_task import STEPS as CLEAN
from agv.tasks.reset_task import STEPS as RESET


def validate_pose(positions, speeds, limits):
    """Each measured limit is (minimum, maximum, maximum speed) in raw units."""
    for values in (positions, speeds, limits):
        if not isinstance(values, dict) or set(values) != set(JOINTS):
            raise ValueError("four measured joints required")
    for joint in JOINTS:
        if not isinstance(limits[joint], (tuple, list)) or len(limits[joint]) != 3:
            raise ValueError(joint)
        low, high, cap = limits[joint]
        pos, speed = positions[joint], speeds[joint]
        if (any(type(v) is not int for v in (low, high, cap, pos, speed))
                or not 0 <= low <= pos <= high <= 65535
                or not 0 < speed <= cap <= 65535):
            raise ValueError(joint)


class PoseManager:
    """Internal symbolic primitives for the simulation worker."""
    def __init__(self, driver):
        self.driver = driver

    def move_to_pose(self, name):
        if name not in CLEAN + RESET + ("OPEN", "CLOSE"):
            raise ValueError("unknown pose")
        self.driver.command(name)

    def home(self):
        self.move_to_pose("HOME")

    def open_gripper(self):
        self.move_to_pose("OPEN")

    def close_gripper(self):
        self.move_to_pose("CLOSE")
