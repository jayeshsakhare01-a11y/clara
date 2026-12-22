"""Lowers the volume while CLARA listens, so music does not drown out your voice."""


class Ducker:
    def __init__(self, system, level: float = 0.12):
        self.system, self.level, self.before, self.set_to = system, level, None, None

    def duck(self) -> None:
        if self.before is not None:  # already lowered
            return
        now = self.system.master_volume()
        if now is not None and now > self.level:
            self.before, self.set_to = now, self.level
            self.system.master_volume(self.level)

    def unduck(self) -> None:
        """Restore the volume, unless you changed it yourself in the meantime."""
        if self.before is not None:
            now = self.system.master_volume()
            if now is None or abs(now - self.set_to) < 0.03:
                self.system.master_volume(self.before)
            self.before = self.set_to = None
