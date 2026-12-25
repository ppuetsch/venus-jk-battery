"""Combines the packs into the one battery that Venus sees."""

from dataclasses import dataclass

from venus_jk_battery.current_limits import LimitCalculation
from venus_jk_battery.measurement import ALARM, WARNING, Alarms, Ampere, Percent, Volt
from venus_jk_battery.situation import Receptions, Situation, SituationAssessment, VictronValues
from venus_jk_battery.smoothing import RiseLimiter, Seconds
from venus_jk_battery.state_of_charge import StateOfChargeEstimate
from venus_jk_battery.voltage import charge_voltage, reported_voltage

CURRENT_RISE_PER_SECOND: Ampere = 3
VOLTAGE_RISE_PER_SECOND: Volt = 0.01


@dataclass(frozen=True)
class BatteryState:
    situation: Situation
    voltage: Volt | None
    current: Ampere | None
    state_of_charge: Percent | None
    capacity_ah: float
    charge_voltage: Volt
    charge_limit: Ampere
    discharge_limit: Ampere
    alarms: Alarms


class Battery:
    def __init__(self) -> None:
        self._situation_assessment = SituationAssessment()
        self._state_of_charge_estimate = StateOfChargeEstimate()
        self._limit_calculation = LimitCalculation()
        self._charge_limiter = RiseLimiter(CURRENT_RISE_PER_SECOND)
        self._discharge_limiter = RiseLimiter(CURRENT_RISE_PER_SECOND)
        self._voltage_limiter = RiseLimiter(VOLTAGE_RISE_PER_SECOND)

    def update(self, now: Seconds, receptions: Receptions, victron: VictronValues) -> BatteryState:
        situation = self._situation_assessment.assess(now, receptions, victron)
        limits = self._limit_calculation.compute(situation)
        return BatteryState(
            situation=situation,
            voltage=reported_voltage(situation),
            current=_total_current(situation),
            state_of_charge=self._state_of_charge_estimate.compute(situation),
            capacity_ah=sum(pack.capacity_ah for pack in (*situation.visible, *situation.silent)),
            charge_voltage=self._voltage_limiter.limit(now, charge_voltage(situation)),
            charge_limit=self._charge_limiter.limit(now, limits.charge),
            discharge_limit=self._discharge_limiter.limit(now, limits.discharge),
            alarms=_alarms(situation),
        )


def _total_current(situation: Situation) -> Ampere | None:
    """The BMS measure more accurately but do not see the current of silent packs."""
    if situation.silent and situation.victron.current is not None:
        return situation.victron.current
    return situation.visible_current if situation.visible else None


def _alarms(situation: Situation) -> Alarms:
    alarms: Alarms = {}
    for measurement in situation.visible.values():
        for name, severity in measurement.alarms.items():
            alarms[name] = max(severity, alarms.get(name, 0))
    if not situation.all_respond():
        alarms["BmsCable"] = ALARM if situation.none_responds() else WARNING
    return alarms
