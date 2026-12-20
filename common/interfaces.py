"""Ports used by Agent 04. No driver imports at module load."""
from abc import ABC, abstractmethod


class ArmController(ABC):
    @abstractmethod
    def get_status(self):
        """Return an atomic snapshot, see the Agent 03 contract."""

    @abstractmethod
    def start(self, task):
        """Return a bool immediately after enqueueing the authorized task."""

    @abstractmethod
    def abort(self):
        """Request cancellation, including when already stopping."""


def equipment_transition(previous, observed, valid):
    """Reference transition for mocks. None denotes no confirmed observation."""
    if previous not in (None, "NORMAL", "FAULT") or observed not in ("NORMAL", "FAULT"):
        raise ValueError("equipment status")
    if valid is not True:
        return previous, False
    return observed, observed == "FAULT" and previous != "FAULT"
