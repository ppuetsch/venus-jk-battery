"""Behaviour of single numbers over time."""

from math import exp

type Seconds = float


class Smoothing:
    """Moving average in which older values lose weight with the time constant."""

    def __init__(self, time_constant: Seconds) -> None:
        self._time_constant = time_constant
        self._previous: Seconds | None = None
        self.value = 0.0

    def add(self, now: Seconds, new_value: float) -> None:
        if self._previous is None:
            self.value = new_value
        else:
            old_weight = exp(-(now - self._previous) / self._time_constant)
            self.value = old_weight * self.value + (1 - old_weight) * new_value
        self._previous = now


class RiseLimiter:
    """Limits fall at once and rise slowly. Without this the control loop oscillates: less current lowers the cell
    voltage, which releases more current, and the cell voltage rises again."""

    def __init__(self, rise_per_second: float) -> None:
        self._rise_per_second = rise_per_second
        self._previous: tuple[Seconds, float] | None = None

    def limit(self, now: Seconds, setpoint: float) -> float:
        if self._previous is not None:
            timestamp, previous_value = self._previous
            setpoint = min(setpoint, previous_value + self._rise_per_second * (now - timestamp))
        self._previous = now, setpoint
        return setpoint
