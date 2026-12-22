class Settling:
    """Measure only continuous, fresh evidence from a single motion epoch."""

    def __init__(self, duration, ttl):
        self.duration = duration
        self.ttl = ttl
        self.reset()

    def reset(self):
        self.start = self.last = self.epoch = None

    def observe(self, now, status):
        stamp = status["updated_at"]
        epoch = status["motion_epoch"]
        if (epoch != self.epoch or stamp < self.last or
                stamp - self.last > self.ttl or now - self.last > self.ttl):
            self.start = now
        self.last = stamp
        self.epoch = epoch
        return stamp - self.start >= self.duration
