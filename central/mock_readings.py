"""Example sensor values for the mock equipment. The mock_ prefix marks them on every screen.

Real equipment does not send these keys, so the dashboard hides them once it is connected.
"""
from math import sin

# key: label, unit, decimals, example normal range
FIELDS = {
    "EQ-01": (("mock_motor_current", "모터 전류", "A", 1, (2.0, 4.0)),
              ("mock_motor_temp", "모터 온도", "℃", 1, (30, 60))),
    "EQ-02": (("mock_window_lux", "검사창 조도", "lx", 0, (300, 700)),
              ("mock_camera_temp", "카메라 온도", "℃", 1, (30, 60))),
}


class Readings:
    """Values follow the fault: a stopped motor draws nothing and cools, a dirty window is darker."""

    def __init__(self):
        self.tick = 0
        self.temp = {"EQ-01": 48.0, "EQ-02": 44.0}

    def sample(self, target, fault):
        self.tick += 1
        wave = sin(self.tick*.7)
        goal = {"EQ-01": 36 if fault else 48, "EQ-02": 44}[target]
        self.temp[target] += (goal-self.temp[target])*.06
        temp = round(self.temp[target]+.3*wave, 1)
        if target == "EQ-01":
            return {"trip": int(fault), "reset": 0, "safe": 1, "healthy": 1,
                    "mock_motor_current": 0.0 if fault else round(3.1+.15*wave, 2), "mock_motor_temp": temp}
        return {"contamination": 48 if fault else 3,
                "mock_window_lux": round((236 if fault else 521)+6*wave), "mock_camera_temp": temp}
