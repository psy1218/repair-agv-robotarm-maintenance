"""Sensor frames for Agent 01 and Agent 02 contract tests."""
from common.constants import TASKS
from common.interfaces import equipment_transition


class Equipment:
    def __init__(self, target, boot_id):
        self.target, self.boot_id = target, boot_id
        self.state = self.event_id = None
        self.sequence = 0

    def sample(self, observed, valid, timestamp, readings):
        self.state, raised = equipment_transition(self.state, observed, valid)
        self.sequence += 1
        if self.state is None:
            return None, None
        frame = dict(execution_mode="SIMULATION", equipment_id=self.target,
                     sensor_valid=valid, sensor_data=readings, status=self.state,
                     timestamp=timestamp, sequence=self.sequence, boot_id=self.boot_id)
        if raised:
            self.event_id = "{}-{}-{}".format(self.target, self.boot_id, self.sequence)
        if self.state == "FAULT":
            frame.update(event_id=self.event_id, error_code=TASKS[self.target][0])
        return frame, dict(frame, priority=2) if raised else None
