import threading
import uuid
from agv.navigation_adapter import NavigationService, fresh
from common.constants import TASKS
from common.protocol import profile
from common.interfaces import ArmController


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


class Navigation(NavigationService):
    """A deterministic worker: the scenario drives each sensor frame."""

    def __init__(self, config, clock):
        self.config, self.clock = config, clock
        self.lock = threading.RLock()
        self.stops = 0
        self.s = dict(state="IDLE", execution_mode="SIMULATION", motion_epoch=0,
                      navigation_id=None, current_area=None, target_area=None,
                      stop_confirmation_method="SIMULATED", error=None,
                      base_stopped=True, docking_confirmed=False,
                      motion_command="STOP", updated_at=clock())

    def navigate_to(self, equipment_id):
        with self.lock:
            if equipment_id not in TASKS or self.s["state"] not in ("IDLE", "STOPPED", "DOCKED"):
                return dict(accepted=False, navigation_id=None, target_area=equipment_id,
                            reason="UNKNOWN_TARGET" if equipment_id not in TASKS else "BUSY")
            self.active_profile = profile(self.config, equipment_id)
            ident = uuid.uuid4().hex
            self.frame(state="NAVIGATING", navigation_id=ident, target_area=equipment_id,
                       motion_command="MOVE", base_stopped=False, docking_confirmed=False)
            return dict(accepted=True, navigation_id=ident, target_area=equipment_id, reason=None)

    def frame(self, **changes):
        with self.lock:
            s = self.s
            if (self.clock() - s["updated_at"] > self.config["status_ttl_sec"]
                    or any(s.get(k) != v for k, v in changes.items())):
                s["motion_epoch"] += 1
            s.update(changes)
            s["updated_at"] = self.clock()

    def dock(self):
        with self.lock:
            self.frame(state="DOCKED", current_area=self.s["target_area"],
                       motion_command="STOP", base_stopped=True, docking_confirmed=True)

    def stop(self):
        with self.lock:
            self.stops += 1
            self.frame(state="STOPPING", motion_command="STOP", docking_confirmed=False,
                       base_stopped=False)
            return True

    def abort(self):
        with self.lock:
            self.stop()
            self.frame(state="ABORTED", navigation_id=None, target_area=None)
            return True

    def get_status(self):
        with self.lock:
            return self.s.copy()

    def _current(self):
        s = self.get_status()
        if fresh(s, "SIMULATION", self.clock(), self.config["status_ttl_sec"]):
            return s
        return {}

    def is_stopped(self):
        s = self._current()
        return s.get("base_stopped") is True and s.get("stop_confirmation_method") == "SIMULATED"

    def is_docked(self):
        s = self._current()
        return (s.get("docking_confirmed") is True and bool(s.get("navigation_id"))
                and s.get("current_area") == s.get("target_area"))

    def get_current_area(self):
        return self._current().get("current_area")


class Arm(ArmController):
    def __init__(self, clock):
        self.clock = clock
        self.starts = self.aborts = 0
        self.s = dict(execution_mode="SIMULATION", arm_safe=True, busy=False,
                      ready=True, error=None, result=None)

    def get_status(self):
        return dict(self.s, updated_at=self.clock())

    def start(self, task):
        self.starts += 1
        self.s.update(task_id=task["task_id"], busy=True, arm_safe=False, result=None)
        return True

    def abort(self):
        self.aborts += 1
        self.s.update(ready=False)
        return True
