import math
from common.constants import TASKS


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def positive(value):
    return number(value) and value > 0


def profile(config, target):
    dock = config["docking"]
    if dock["shared_profile"] is True:
        return dock
    if dock["shared_profile"] is False:
        return config["equipment"][target]["docking"]
    raise ValueError("shared_profile")


def calibrated(config, target):
    try:
        eq = config["equipment"][target]
        dock = profile(config, target)
        arm = config["arm"]
        pose = arm["home_pose"]
        return (dock["calibrated"] is True and arm["calibrated"] is True
                and dock["approach_direction"] == "FRONT"
                and positive(dock["target_distance_cm"])
                and all(positive(dock["tolerance"][k]) for k in
                        ("longitudinal_cm", "lateral_cm", "yaw_deg"))
                and positive(eq["target_height_cm"])
                and number(eq["target_lateral_offset_cm"])
                and number(eq["contact_offset_cm"])
                and (target != "EQ-02" or (positive(eq["window_width_cm"])
                     and positive(eq["window_height_cm"])))
                and all(number(pose[k]) for k in
                        ("base", "shoulder", "elbow", "gripper")))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def valid_task(config, task):
    target = task.get("equipment_id")
    if not isinstance(target, str) or target not in TASKS:
        return False
    eq = config["equipment"][target]
    return (isinstance(task.get("task_id"), str) and bool(task["task_id"].strip())
            and task.get("execution_mode") == config["execution_mode"]
            and (task.get("error_code"), task.get("cmd_string")) == TASKS[target]
            and task.get("arg_string", target) == target
            and (eq["error_code"], eq["task"]) == TASKS[target]
            and (config["execution_mode"] == "SIMULATION" or calibrated(config, target)))
