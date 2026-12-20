import threading
import time
from copy import deepcopy

from agv.navigation_adapter import aligned, fresh, matches
from agv.state_machine import Settling
from common.constants import TERMINAL, WORK
from common.protocol import positive, valid_task


class TaskExecutor:
    """Single command gateway. All port methods must be bounded, nonblocking."""

    def __init__(self, config, nav, arm, clock=time.monotonic):
        self.config = deepcopy(config)
        self.mode = config["execution_mode"]
        self.ttl = config["status_ttl_sec"]
        duration = config["docking"]["settle_time_sec"]
        if self.mode not in ("REAL", "SIMULATION") or not all(positive(x) for x in (
                duration, self.ttl, config["navigation_timeout_sec"],
                config["work_timeout_sec"], config["verification_timeout_sec"])):
            raise ValueError("mode or timing")
        self.timer = Settling(duration, self.ttl)
        self.nav, self.arm, self.clock = nav, arm, clock
        self.lock = threading.RLock()
        self.connected = self.manual = False
        self.task = self.nav_id = self.area = self.reason = None
        self.seen_tasks, self.seen_nav = set(), set()
        self.state, self.owner = "IDLE", None
        self.history = []
        self.last_stamp = None

    def _state(self, state):
        if self.state != state:
            self.history.append(state)
        self.state = state

    def set_connected(self, connected):
        with self.lock:
            self.connected = connected is True
            if not self.connected and self.owner and self.state not in TERMINAL:
                self._halt("MQTT_DISCONNECTED")

    def _halt(self, reason, state="FAILED"):
        self.reason = reason
        self.timer.reset()
        self.owner = "LOCKED"
        self._state(state)
        for request in (self.nav.abort, self.arm.abort):
            try:
                request()
            except Exception as exc:
                self.reason += "/" + type(exc).__name__
        return False

    def abort(self):
        with self.lock:
            return self._halt("ABORT", "ABORTED")

    def stop(self):
        with self.lock:
            try:
                self.nav.stop()
            finally:
                self._halt("STOP", "ABORTED")

    def _idle_nav(self):
        s = self.nav.get_status()
        return (fresh(s, self.mode, self.clock(), self.ttl)
                and s.get("error", True) is None and s.get("state") in
                ("IDLE", "STOPPED", "DOCKED") and s.get("base_stopped") is True
                and s.get("motion_command") == "STOP"
                and s.get("stop_confirmation_method") ==
                ("SIMULATED" if self.mode == "SIMULATION" else "VELOCITY_SENSOR"))

    def manual_move(self, submit, duration=0.25):
        """submit enqueues one expiring manual command. Same lock as AUTO."""
        with self.lock:
            if self.owner == "ARM":
                return self._halt("MOVE_DURING_WORK", "ABORTED")
            if self.state != "IDLE" or self.owner or not self.connected:
                return False
            try:
                if (not positive(duration) or duration > self.ttl
                        or not self._idle_nav() or not self._safe()):
                    return False
                self.owner, self.manual = "NAV", True
                self.deadline = self.clock() + duration
                self.stopping = False
                if submit() is True:
                    return True
                return self._halt("MANUAL_REJECTED")
            except Exception:
                return self._halt("MANUAL_ERROR")

    def _arm_status(self):
        s = self.arm.get_status()
        if (not fresh(s, self.mode, self.clock(), self.ttl)
                or s.get("error", True) is not None):
            raise ValueError("ARM_STATUS")
        return s

    def _safe(self):
        s = self._arm_status()
        return s.get("arm_safe") is True and s.get("busy") is False

    def dispatch(self, task):
        """Accept a locally validated, unexpired command from the scheduler."""
        with self.lock:
            if self.owner == "ARM":
                return self._halt("MOVE_DURING_WORK", "ABORTED")
            if self.state != "IDLE" or self.owner or self.manual or not self.connected:
                return False
            try:
                task = deepcopy(task)
                if (not valid_task(self.config, task) or task["task_id"] in self.seen_tasks
                        or not self._idle_nav() or not self._safe()):
                    return False
                self.owner, self.task = "NAV", task
                self.seen_tasks.add(task["task_id"])
                self._state("DISPATCHED")
                ack = self.nav.navigate_to(task["equipment_id"])
                ident = ack.get("navigation_id")
                if (ack.get("accepted") is not True or not isinstance(ident, str)
                        or not ident.strip() or ident in self.seen_nav
                        or ack.get("target_area") != task["equipment_id"]):
                    return self._halt("NAV_REJECTED")
                self.nav_id = ident
                self.last_stamp = None
                self.seen_nav.add(ident)
                self._state("ACCEPTED")
                self.deadline = self.clock() + self.config["navigation_timeout_sec"]
                self._state("NAVIGATING")
                return True
            except Exception as exc:
                return self._halt(str(exc))

    def tick(self):
        with self.lock:
            try:
                if self.manual and self.owner == "NAV":
                    s = self.nav.get_status()
                    now = self.clock()
                    if (not self._safe() or not fresh(s, self.mode, now, self.ttl)
                            or s.get("error", True) is not None):
                        self._halt("MANUAL_UNSAFE")
                    elif self.stopping and self._idle_nav():
                        self.manual, self.owner = False, None
                    elif now >= self.deadline:
                        if self.stopping or self.nav.stop() is not True:
                            self._halt("STOP_TIMEOUT")
                        else:
                            self.stopping = True
                            self.deadline = now + self.ttl
                elif self.task and self.state not in TERMINAL:
                    self._poll()
            except Exception as exc:
                self._halt(str(exc))
            return self.state

    def _poll(self):
        s = self.nav.get_status()
        arm = self._arm_status()
        now = self.clock()
        if now >= self.deadline:
            return self._halt("TIMEOUT", "UNRESOLVED" if self.state == "VERIFYING" else "FAILED")
        if (not self.connected or self.manual or not valid_task(self.config, self.task)
                or not fresh(s, self.mode, now, self.ttl)
                or not matches(s, self.task, self.nav_id)):
            return self._halt("INVALID_STATUS")
        if self.last_stamp is not None and (
                s["updated_at"] < self.last_stamp or now - self.last_stamp > self.ttl):
            return self._halt("STATUS_GAP")
        self.last_stamp = s["updated_at"]
        self.area = s.get("current_area")
        safe = arm.get("arm_safe") is True and arm.get("busy") is False
        if self.state not in WORK and not safe:
            return self._halt("ARM_UNSAFE")
        if not aligned(s, self.task["equipment_id"], self.mode):
            self.timer.reset()
            if self.owner == "ARM":
                return self._halt("DOCK_LOST")
            self._state(s["state"] if s["state"] in ("NAVIGATING", "ARRIVED", "DOCKING")
                        else "DOCKING")
            return
        if self.state in ("NAVIGATING", "ARRIVED", "DOCKING"):
            self._state("DOCKED")
        if not self.timer.observe(now, s):
            if self.owner == "ARM":
                return self._halt("CONTINUITY_LOST")
            self._state("SETTLING")
            return
        if self.owner == "NAV":
            if arm.get("ready") is not True:
                return self._halt("ARM_NOT_READY")
            self.owner = "ARM"
            self._state("WORK_READY")
        elif self.state == "WORK_READY":
            if arm.get("ready") is not True or self.arm.start(deepcopy(self.task)) is not True:
                return self._halt("ARM_REJECTED")
            self.deadline = now + self.config["work_timeout_sec"]
            self._state("RESETTING" if self.task["cmd_string"] == "RESET" else "CLEANING")
        elif self.state in WORK:
            if arm.get("task_id") != self.task["task_id"]:
                return self._halt("ARM_TASK")
            if arm.get("result") == "SUCCESS" and safe:
                self.deadline = now + self.config["verification_timeout_sec"]
                self._state("VERIFYING")
            elif arm.get("result") is not None or arm.get("busy") is not True:
                return self._halt("ARM_FAILED")

    def verified(self, task_id, equipment_id, recovered):
        """Only the central verification handler may supply this decision."""
        with self.lock:
            if (self.state != "VERIFYING" or task_id != self.task["task_id"]
                    or equipment_id != self.task["equipment_id"] or self.tick() != "VERIFYING"):
                return False
            if recovered is not True:
                return self._halt("NOT_RECOVERED", "UNRESOLVED")
            self._state("COMPLETED")
            self.timer.reset()
            self.task = self.nav_id = self.owner = None
            self._state("IDLE")
            return True
