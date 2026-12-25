"""Translates the battery state into the paths under which Venus and Home Assistant read it."""

from venus_jk_battery.battery import BatteryState
from venus_jk_battery.current_limits import charge_limits_per_pack
from venus_jk_battery.measurement import CELL_COUNT, Measurement
from venus_jk_battery.packs import PACKS, Pack
from venus_jk_battery.situation import Situation
from venus_jk_battery.voltage import DISCHARGE_CUTOFF_VOLTAGE

type DbusPath = str
type Value = float | str | None
type Values = dict[DbusPath, Value]

ALARM_NAMES = (
    "LowVoltage",
    "HighVoltage",
    "LowCellVoltage",
    "HighCellVoltage",
    "LowSoc",
    "HighChargeCurrent",
    "HighDischargeCurrent",
    "CellImbalance",
    "InternalFailure",
    "HighChargeTemperature",
    "LowChargeTemperature",
    "HighTemperature",
    "LowTemperature",
    "HighInternalTemperature",
    "BmsCable",
)


def dbus_values(state: BatteryState) -> Values:
    """Always returns the same paths. Unknown values are None, which Venus shows as not available."""
    pack_values = [_pack_values(pack, state.situation) for pack in PACKS]
    values = _readings(state) | _limits(state) | _modules(state.situation) | _extreme_values(state.situation)
    values |= {f"/Alarms/{name}": state.alarms.get(name, 0) for name in ALARM_NAMES}
    return values | {path: value for values_of_pack in pack_values for path, value in values_of_pack.items()}


def _readings(state: BatteryState) -> Values:
    power = None if state.voltage is None or state.current is None else state.voltage * state.current
    missing_charge = None if state.state_of_charge is None else state.capacity_ah * (state.state_of_charge / 100 - 1)
    temperatures = [
        degrees for measurement in state.situation.visible.values() for degrees in measurement.cell_temperatures
    ]
    return {
        "/Dc/0/Voltage": _rounded(state.voltage, 2),
        "/Dc/0/Current": _rounded(state.current, 2),
        "/Dc/0/Power": _rounded(power, 0),
        "/Dc/0/Temperature": _rounded(sum(temperatures) / len(temperatures), 1) if temperatures else None,
        "/Soc": _rounded(state.state_of_charge, 1),
        "/InstalledCapacity": state.capacity_ah,
        "/ConsumedAmphours": _rounded(missing_charge, 1),
        "/Balancing": int(any(measurement.balancing for measurement in state.situation.visible.values())),
    }


def _limits(state: BatteryState) -> Values:
    return {
        "/Info/MaxChargeVoltage": _rounded(state.charge_voltage, 2),
        "/Info/BatteryLowVoltage": DISCHARGE_CUTOFF_VOLTAGE,
        "/Info/MaxChargeCurrent": _rounded(state.charge_limit, 1),
        "/Info/MaxDischargeCurrent": _rounded(state.discharge_limit, 1),
        "/Io/AllowToCharge": int(state.charge_limit > 0),
        "/Io/AllowToDischarge": int(state.discharge_limit > 0),
    }


def _modules(situation: Situation) -> Values:
    measurements = situation.visible.values()
    return {
        "/System/NrOfCellsPerBattery": CELL_COUNT,
        "/System/NrOfModulesOnline": len(situation.visible),
        "/System/NrOfModulesOffline": len(PACKS) - len(situation.visible),
        "/System/NrOfModulesBlockingCharge": sum(not measurement.charge_allowed for measurement in measurements),
        "/System/NrOfModulesBlockingDischarge": sum(not measurement.discharge_allowed for measurement in measurements),
    }


def _extreme_values(situation: Situation) -> Values:
    cells = [
        (voltage, f"{pack.identifier} {number}")
        for pack, measurement in situation.visible.items()
        for number, voltage in enumerate(measurement.cell_voltages, start=1)
    ]
    temperatures = [
        (degrees, f"{pack.identifier} T{number}")
        for pack, measurement in situation.visible.items()
        for number, degrees in enumerate(measurement.cell_temperatures, start=1)
    ]
    lowest, highest = min(cells, default=(None, None)), max(cells, default=(None, None))
    coldest, warmest = min(temperatures, default=(None, None)), max(temperatures, default=(None, None))
    return {
        "/System/MinCellVoltage": lowest[0],
        "/System/MinVoltageCellId": lowest[1],
        "/System/MaxCellVoltage": highest[0],
        "/System/MaxVoltageCellId": highest[1],
        "/System/MinCellTemperature": coldest[0],
        "/System/MinTemperatureCellId": coldest[1],
        "/System/MaxCellTemperature": warmest[0],
        "/System/MaxTemperatureCellId": warmest[1],
    }


def _pack_values(pack: Pack, situation: Situation) -> Values:
    measurement = situation.visible.get(pack)
    charge_limit = _rounded(charge_limits_per_pack(situation).get(pack), 1)
    values = {"State": _status(pack, situation), "MaxChargeCurrent": charge_limit} | _pack_readings(measurement)
    return {f"/Packs/{pack.identifier}/{name}": value for name, value in values.items()}


def _status(pack: Pack, situation: Situation) -> str:
    if pack in situation.visible:
        return "online"
    return "disconnected" if pack in situation.disconnected else "silent"


def _pack_readings(measurement: Measurement | None) -> Values:
    if measurement is None:
        return dict.fromkeys(_pack_readings(EMPTY_MEASUREMENT))
    return {
        "Voltage": measurement.voltage,
        "Current": measurement.current,
        "Soc": measurement.state_of_charge,
        "ChargeCycles": measurement.charge_cycles,
        "MosTemperature": measurement.mosfet_temperature,
        "Temperature1": measurement.cell_temperatures[0],
        "Temperature2": measurement.cell_temperatures[1],
        "AllowToCharge": int(measurement.charge_allowed),
        "AllowToDischarge": int(measurement.discharge_allowed),
        "Balancing": int(measurement.balancing),
        **{f"Cell{number}": voltage for number, voltage in enumerate(measurement.cell_voltages, start=1)},
        **{f"Alarms/{name}": measurement.alarms.get(name, 0) for name in ALARM_NAMES if name != "BmsCable"},
    }


EMPTY_MEASUREMENT = Measurement(
    cell_voltages=(0.0,) * CELL_COUNT,
    mosfet_temperature=0,
    cell_temperatures=(0, 0),
    voltage=0,
    current=0,
    state_of_charge=0,
    charge_cycles=0,
    capacity=0,
    charge_allowed=False,
    discharge_allowed=False,
    balancing=False,
    alarms={},
    manufacture_date="",
    version="",
)
"""Only provides the value names for packs that do not respond."""


def _rounded(value: float | None, decimals: int) -> float | None:
    return None if value is None else round(value, decimals)
