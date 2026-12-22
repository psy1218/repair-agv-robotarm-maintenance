from abc import ABC, abstractmethod
from common.constants import NAV_STATES
from common.protocol import number


class NavigationService(ABC):
    @abstractmethod
    def navigate_to(self, equipment_id):
        """Enqueue only. Return accepted, navigation_id, target_area, reason."""

    @abstractmethod
    def stop(self):
        """Request immediate stop without waiting for inference."""

    @abstractmethod
    def abort(self):
        """Invalidate the active request and request stop."""

    @abstractmethod
    def is_stopped(self):
        """False for stale or unknown feedback."""

    @abstractmethod
    def is_docked(self):
        """True only for the active target."""

    @abstractmethod
    def get_current_area(self):
        """Return HOME, EQ-01, EQ-02 or None."""

    @abstractmethod
    def get_status(self):
        """Return one atomic snapshot, never refresh timestamps on read."""


def fresh(snapshot, mode, now, ttl):
    stamp = snapshot.get("updated_at")
    return (snapshot.get("execution_mode") == mode and number(stamp)
            and 0 <= now - stamp <= ttl)


def matches(s, task, nav_id):
    return (s.get("navigation_id") == nav_id
            and s.get("target_area") == task["equipment_id"]
            and s.get("state") in NAV_STATES and "error" in s and s["error"] is None
            and s["state"] not in ("FAILED", "ABORTED", "IDLE")
            and type(s.get("motion_epoch")) is int and s["motion_epoch"] >= 0)


def aligned(s, target, mode):
    method = "SIMULATED" if mode == "SIMULATION" else "VELOCITY_SENSOR"
    return (s["state"] in ("DOCKED", "STOPPED")
            and s.get("current_area") == target
            and s.get("base_stopped") is True
            and s.get("docking_confirmed") is True
            and s.get("motion_command") == "STOP"
            and s.get("stop_confirmation_method") == method)
