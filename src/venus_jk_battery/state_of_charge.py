"""State of charge of the whole battery, even when single packs do not respond."""

from venus_jk_battery.measurement import Percent
from venus_jk_battery.packs import Pack
from venus_jk_battery.situation import Situation


class StateOfChargeEstimate:
    """Parallel packs charge and discharge together. A silent pack therefore gets the mean change of the visible
    ones. That way the published state of charge does not jump when a pack falls silent."""

    def __init__(self) -> None:
        self._states_of_charge: dict[Pack, Percent] = {}

    def compute(self, situation: Situation) -> Percent | None:
        measured = {pack: measurement.state_of_charge for pack, measurement in situation.visible.items()}
        change = self._mean_change(measured)
        estimated = {
            pack: min(100, max(0, self._states_of_charge[pack] + change))
            for pack in situation.silent
            if pack in self._states_of_charge
        }
        self._states_of_charge |= measured | estimated
        return _weighted_by_capacity(measured | estimated)

    def _mean_change(self, measured: dict[Pack, Percent]) -> Percent:
        changes = [
            state_of_charge - self._states_of_charge[pack]
            for pack, state_of_charge in measured.items()
            if pack in self._states_of_charge
        ]
        return sum(changes) / len(changes) if changes else 0


def _weighted_by_capacity(states_of_charge: dict[Pack, Percent]) -> Percent | None:
    if not states_of_charge:
        return None
    capacity = sum(pack.capacity_ah for pack in states_of_charge)
    return sum(pack.capacity_ah * state_of_charge for pack, state_of_charge in states_of_charge.items()) / capacity
