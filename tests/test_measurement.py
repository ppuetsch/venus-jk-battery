import json
from dataclasses import asdict

import pytest
from build_telegram import with_replaced_fields
from case_files import RECORDED, REFERENCE, SYNTHETIC, load_telegrams

from venus_jk_battery.measurement import (
    STATE_OF_CHARGE,
    VOLTAGE,
    ImplausibleMeasurementError,
    Measurement,
    parse_measurement,
)
from venus_jk_battery.packs import OLD_LF304, UnknownPackError, identify_pack
from venus_jk_battery.telegram import CELL_VOLTAGES, InvalidTelegramError

TELEGRAMS = load_telegrams(RECORDED) | load_telegrams(SYNTHETIC)
REFERENCE_VALUES = {
    row["case"]: row["values"] for row in map(json.loads, REFERENCE.read_text(encoding="utf-8").splitlines())
}
VALID = [case for case, values in REFERENCE_VALUES.items() if values is not None]
DEFECTIVE = [case for case, values in REFERENCE_VALUES.items() if values is None]
TEMPLATE = TELEGRAMS["old_lf304/discharge/01"]
PROTECTION_CHIP_ALARM = "InternalFailure"
NAMES_IN_THE_OLD_DRIVER = {"Alt LF304": "Alt LF304", "Neu MB31": "Neu MB310", "Neu LF304": "Neu LF304"}


def alarms_as_in_the_reference(measurement: Measurement) -> dict[str, int]:
    """The old driver did not know the protection chip alarm."""
    return {name: severity for name, severity in measurement.alarms.items() if name != PROTECTION_CHIP_ALARM}


def victron_name(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_"))


@pytest.mark.parametrize("case", VALID)
def test_readings_match_the_reference(case: str) -> None:
    measurement = parse_measurement(TELEGRAMS[case])
    reference = REFERENCE_VALUES[case]
    expected = {name: value for name, value in reference.items() if name in asdict(measurement) and name != "alarms"}

    assert {name: asdict(measurement)[name] for name in expected} == {
        **expected,
        "cell_voltages": tuple(expected["cell_voltages"]),
    }
    assert measurement.cell_temperatures == (reference["temperature_1"], reference["temperature_2"])
    assert alarms_as_in_the_reference(measurement) == {
        victron_name(name): severity for name, severity in reference["alarms"].items() if severity
    }


@pytest.mark.parametrize("case", VALID)
def test_pack_is_identified_by_content(case: str) -> None:
    pack = identify_pack(parse_measurement(TELEGRAMS[case]))

    assert NAMES_IN_THE_OLD_DRIVER[pack.name] == REFERENCE_VALUES[case]["pack"]


@pytest.mark.parametrize("case", DEFECTIVE)
def test_defective_telegrams_are_rejected(case: str) -> None:
    with pytest.raises(InvalidTelegramError):
        parse_measurement(TELEGRAMS[case])


@pytest.mark.parametrize("case", [case for case in TELEGRAMS if case.startswith("alarm/protection_chip")])
def test_protection_chip_is_reported(case: str) -> None:
    assert parse_measurement(TELEGRAMS[case]).alarms == {PROTECTION_CHIP_ALARM: 1}


@pytest.mark.parametrize(
    "replacements",
    [
        {STATE_OF_CHARGE: bytes([101])},
        {CELL_VOLTAGES: bytes([3, 1]) + (3300).to_bytes(2, "big")},
        {CELL_VOLTAGES: bytes([48]) + b"".join(bytes([number, 0, 0]) for number in range(1, 17))},
        {CELL_VOLTAGES: bytes([48]) + b"".join(bytes([number, 0x20, 0]) for number in range(1, 17))},
    ],
    ids=["state_of_charge", "one_cell", "zero_volt", "eight_volt"],
)
def test_implausible_values_reject_the_telegram(replacements: dict[int, bytes]) -> None:
    with pytest.raises(ImplausibleMeasurementError):
        parse_measurement(with_replaced_fields(TEMPLATE, replacements))


def test_a_missing_field_rejects_the_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("venus_jk_battery.measurement.parse_fields", lambda _telegram: {VOLTAGE: b"\x14\xb4"})

    with pytest.raises(ImplausibleMeasurementError, match="0x79"):
        parse_measurement(TEMPLATE)


def test_unknown_pack_is_rejected() -> None:
    foreign = with_replaced_fields(TEMPLATE, {0xAA: (100).to_bytes(4, "big")})

    assert identify_pack(parse_measurement(TEMPLATE)) is OLD_LF304
    with pytest.raises(UnknownPackError):
        identify_pack(parse_measurement(foreign))
