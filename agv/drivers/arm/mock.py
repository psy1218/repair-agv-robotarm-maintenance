"""Symbolic feedback only. No vendor imports."""


class MockDriver:
    def __init__(self):
        self.history = []
        self.position = "HOME"
        self.pending = None

    def command(self, pose):
        self.history.append(pose)
        self.pending = pose

    def sample(self):
        if self.pending is not None:
            self.position, self.pending = self.pending, None
        return self.position, True

    def stop(self):
        self.pending = None
