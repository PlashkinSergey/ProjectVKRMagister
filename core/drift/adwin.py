"""Обёртка над ADWIN из библиотеки river."""
from river import drift as river_drift


class ADWIN:
    def __init__(self, delta: float = 0.002):
        self._adwin = river_drift.ADWIN(delta=delta)
        self.drift_detected = False

    def update(self, value: float) -> None:
        self._adwin.update(value)
        self.drift_detected = bool(self._adwin.drift_detected)

    @property
    def width(self) -> int:
        return int(self._adwin.width)