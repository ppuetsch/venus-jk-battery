from dataclasses import replace

from builders import AT_REST, NEW_LF304, NEW_MB31, OLD_LF304, PACKS, Installation, situation

from venus_jk_battery.battery import BatteryState
from venus_jk_battery.dbus_values import ALARM_NAMES, dbus_values


def test_paths_stay_the_same_in_every_failure() -> None:
    installation = Installation()
    healthy = dbus_values(installation.run(1))
    installation.silent_packs = {NEW_MB31}
    one_silent = dbus_values(installation.run(10))
    installation.silent_packs = set(PACKS)
    all_silent = dbus_values(installation.run(10))

    assert list(healthy) == list(one_silent) == list(all_silent)


def test_values_for_venus() -> None:
    installation = Installation()
    installation.current(-90)

    values = dbus_values(installation.run(1))

    assert values["/Dc/0/Current"] == -90
    assert values["/Dc/0/Power"] == -4781
    assert values["/ConsumedAmphours"] == -461
    assert values["/Info/MaxChargeVoltage"] == 55.2
    assert values["/System/NrOfModulesOnline"] == 3
    assert values["/System/MinVoltageCellId"] == "AltLf304 1"
    assert values["/Packs/NeuMb31/Current"] == -30


def test_silent_pack_shows_no_old_values() -> None:
    installation = Installation()
    installation.run(1)
    installation.silent_packs = {NEW_MB31}

    values = dbus_values(installation.run(10))

    assert values["/Packs/NeuMb31/State"] == "silent"
    assert values["/Packs/AltLf304/State"] == "online"
    pack_values = [value for path, value in values.items() if path.startswith("/Packs/NeuMb31/")]
    assert pack_values == ["silent"] + [None] * (len(pack_values) - 1)
    assert values["/System/NrOfModulesOffline"] == 1
    assert values["/Alarms/BmsCable"] == 1


def test_without_any_response_readings_are_unknown() -> None:
    installation = Installation()
    installation.run(1)
    installation.victron_reachable = False
    installation.silent_packs = set(PACKS)

    values = dbus_values(installation.run(10))

    assert values["/Dc/0/Voltage"] is None
    assert values["/Dc/0/Power"] is None
    assert values["/System/MaxCellVoltage"] is None
    assert values["/Info/MaxChargeCurrent"] == 0
    assert values["/Io/AllowToCharge"] == 0


def test_all_paths_and_values() -> None:
    """Venus and Home Assistant read exactly these names. Otherwise a typo would only show up at the installation."""
    old = replace(
        AT_REST,
        cell_voltages=(3.301, *(3.32,) * 14, 3.354),
        cell_temperatures=(17, 18),
        current=-20.5,
        state_of_charge=61,
        discharge_allowed=False,
        balancing=True,
        alarms={"LowSoc": 2},
    )
    new = replace(AT_REST, cell_temperatures=(19, 21), charge_allowed=False, charge_cycles=7, voltage=53.2)
    state = BatteryState(
        situation=situation({OLD_LF304: old, NEW_LF304: new}, disconnected=[NEW_MB31]),
        voltage=53.204,
        current=-20.496,
        state_of_charge=60.04,
        capacity_ah=608,
        charge_voltage=55.121,
        charge_limit=100.04,
        discharge_limit=0,
        alarms={"LowSoc": 2, "BmsCable": 1},
    )

    values = dbus_values(state)

    without_alarms = {path: value for path, value in values.items() if "Alarms" not in path}
    assert without_alarms == {
        "/Dc/0/Voltage": 53.2,
        "/Dc/0/Current": -20.5,
        "/Dc/0/Power": -1090,
        "/Dc/0/Temperature": 18.8,
        "/Soc": 60.0,
        "/InstalledCapacity": 608,
        "/ConsumedAmphours": -243.0,
        "/Balancing": 1,
        "/Info/MaxChargeVoltage": 55.12,
        "/Info/BatteryLowVoltage": 49.6,
        "/Info/MaxChargeCurrent": 100.0,
        "/Info/MaxDischargeCurrent": 0,
        "/Io/AllowToCharge": 1,
        "/Io/AllowToDischarge": 0,
        "/System/NrOfCellsPerBattery": 16,
        "/System/NrOfModulesOnline": 2,
        "/System/NrOfModulesOffline": 1,
        "/System/NrOfModulesBlockingCharge": 1,
        "/System/NrOfModulesBlockingDischarge": 1,
        "/System/MinCellVoltage": 3.301,
        "/System/MinVoltageCellId": "AltLf304 1",
        "/System/MaxCellVoltage": 3.354,
        "/System/MaxVoltageCellId": "AltLf304 16",
        "/System/MinCellTemperature": 17,
        "/System/MinTemperatureCellId": "AltLf304 T1",
        "/System/MaxCellTemperature": 21,
        "/System/MaxTemperatureCellId": "NeuLf304 T2",
        **pack_paths("AltLf304", "online", (100, 53.12, -20.5, 61, 100, 22, 17, 18, 1, 0, 1), old.cell_voltages),
        **pack_paths("NeuLf304", "online", (0, 53.2, 0, 50, 7, 22, 19, 21, 0, 1, 0), new.cell_voltages),
        **pack_paths("NeuMb31", "disconnected", (None,) * 11, (None,) * 16),
    }


def pack_paths(
    pack: str, status: str, values: tuple[float | None, ...], cells: tuple[float | None, ...]
) -> dict[str, float | str | None]:
    names = (
        "MaxChargeCurrent",
        "Voltage",
        "Current",
        "Soc",
        "ChargeCycles",
        "MosTemperature",
        "Temperature1",
        "Temperature2",
        "AllowToCharge",
        "AllowToDischarge",
        "Balancing",
    )
    named = {"State": status, **dict(zip(names, values, strict=True))}
    named |= {f"Cell{number}": voltage for number, voltage in enumerate(cells, start=1)}
    return {f"/Packs/{pack}/{name}": value for name, value in named.items()}


def test_alarms_are_published_for_the_battery_and_per_pack() -> None:
    installation = Installation()
    installation.measurements[OLD_LF304] = replace(AT_REST, alarms={"LowSoc": 2})

    values = dbus_values(installation.run(1))

    assert {path: value for path, value in values.items() if "/Alarms/" in path and value} == {
        "/Alarms/LowSoc": 2,
        "/Packs/AltLf304/Alarms/LowSoc": 2,
    }
    assert {path for path in values if path.startswith("/Alarms/")} == {f"/Alarms/{name}" for name in ALARM_NAMES}
    assert "/Packs/AltLf304/Alarms/BmsCable" not in values
