import json
from pathlib import Path

from agv.task_executor import TaskExecutor
from common.constants import TASKS
from simulator.agv_simulator import Arm, Clock, Navigation


def config():
    path = Path(__file__).resolve().parents[1] / "common/config.example.json"
    return json.loads(path.read_text(encoding="utf-8"))


def command(target="EQ-02", mode="SIMULATION"):
    code, name = TASKS[target]
    return dict(task_id="test-" + target, equipment_id=target, error_code=code,
                cmd_string=name, execution_mode=mode)


def scenario(target):
    cfg, clock = config(), Clock()
    nav, arm = Navigation(cfg, clock), Arm(clock)
    ex = TaskExecutor(cfg, nav, arm, clock)
    ex.set_connected(True)
    task = command(target)
    if not ex.dispatch(task):
        raise RuntimeError("dispatch")
    for state in ("ARRIVED", "DOCKING"):
        nav.frame(state=state, current_area=target)
        ex.tick()
    nav.dock()
    ex.tick()
    for _ in range(4):
        clock.advance(0.25)
        nav.frame()
        ex.tick()
    ex.tick()
    arm.s.update(busy=False, arm_safe=True, result="SUCCESS")
    ex.tick()
    if not ex.verified(task["task_id"], target, True):
        raise RuntimeError(ex.history)
    return ex.history


if __name__ == "__main__":
    for equipment in sorted(TASKS):
        print("SIMULATION", equipment, " -> ".join(scenario(equipment)))
