"""Creates from a real telegram the cases that cannot safely occur at the installation."""

from collections.abc import Sequence

from build_telegram import with_replaced_fields
from case_files import RECORDED, SYNTHETIC, Telegrams, load_telegrams, write_telegrams

from venus_jk_battery.telegram import CELL_VOLTAGES, END_MARKER, END_MARKER_POSITION, FieldId

TEMPLATE = "new_mb31/discharge/01"
CELL_COUNT = 16
RESTING_VOLTAGE_MV = 3320

MOSFET_TEMPERATURE = 0x80
TEMPERATURE_1 = 0x81
TEMPERATURE_2 = 0x82
CURRENT = 0x84
STATE_OF_CHARGE = 0x85
ALARMS = 0x8B
SWITCH_STATE = 0x8C

CHARGE_DIRECTION = 0x8000
ALARM_BITS = {
    "state_of_charge_low": 0,
    "mosfet_hot": 1,
    "overvoltage": 2,
    "undervoltage": 3,
    "battery_hot": 4,
    "charge_current_high": 5,
    "discharge_current_high": 6,
    "cell_imbalance": 7,
    "enclosure_hot": 8,
    "battery_cold": 9,
    "cell_overvoltage": 10,
    "cell_undervoltage": 11,
    "protection_chip_a": 12,
    "protection_chip_b": 13,
}


def two_bytes(value: int) -> bytes:
    return value.to_bytes(2, "big")


def temperature(degrees: int) -> bytes:
    """The protocol sends −1 °C as 101 and −40 °C as 140."""
    return two_bytes(degrees if degrees >= 0 else 100 - degrees)


def current(ampere: float) -> bytes:
    """Positive is charging, as at Victron."""
    hundredths = round(abs(ampere) * 100)
    return two_bytes(hundredths | CHARGE_DIRECTION if ampere > 0 else hundredths)


def cell_voltages(millivolt: Sequence[int]) -> bytes:
    entries = b"".join(bytes([number]) + two_bytes(value) for number, value in enumerate(millivolt, start=1))
    return bytes([len(entries)]) + entries


def one_cell_deviates(millivolt: int) -> bytes:
    return cell_voltages([RESTING_VOLTAGE_MV] * (CELL_COUNT - 1) + [millivolt])


def alarm_cases(template: bytes) -> Telegrams:
    """The old driver assigns temperature alarms differently per current direction, hence both directions."""
    return {
        f"alarm/{name}/{direction}": with_replaced_fields(
            template, {ALARMS: two_bytes(1 << bit), CURRENT: current(ampere)}
        )
        for name, bit in ALARM_BITS.items()
        for direction, ampere in (("charge", 50.0), ("discharge", -50.0))
    }


def reading_cases(template: bytes) -> Telegrams:
    replacements: dict[str, dict[FieldId, bytes]] = {
        **{
            f"temperature/{degrees}": {
                MOSFET_TEMPERATURE: temperature(20),
                TEMPERATURE_1: temperature(degrees),
                TEMPERATURE_2: temperature(15),
            }
            for degrees in (-20, -10, -1, 0, 5, 55, 98, 99, 100)
        },
        **{f"current/{ampere}": {CURRENT: current(ampere)} for ampere in (-200.0, -0.01, 0.0, 0.01, 150.0)},
        **{f"state_of_charge/{percent}": {STATE_OF_CHARGE: bytes([percent])} for percent in (0, 1, 99, 100)},
        **{f"cell/{value}_mv": {CELL_VOLTAGES: one_cell_deviates(value)} for value in (2500, 3450, 3500, 3650, 3800)},
        **{f"switch_state/{bits:04b}": {SWITCH_STATE: two_bytes(bits)} for bits in range(16)},
    }
    return {case: with_replaced_fields(template, fields) for case, fields in replacements.items()}


def flipped_bit(telegram: bytes, position: int) -> bytes:
    corrupted = bytearray(telegram)
    corrupted[position] ^= 0x01
    return bytes(corrupted)


def defective_cases(template: bytes) -> Telegrams:
    half = len(template) // 2
    return {
        "defective/empty": b"",
        "defective/only_start_marker": template[:2],
        "defective/cut_in_half": template[:half],
        "defective/last_byte_missing": template[:-1],
        "defective/start_missing": template[half:],
        "defective/start_marker_corrupted": flipped_bit(template, 0),
        "defective/cell_voltage_corrupted": flipped_bit(template, 14),
        "defective/end_marker_corrupted": flipped_bit(template, END_MARKER_POSITION),
        "defective/checksum_corrupted": flipped_bit(template, -1),
        "defective/only_padding": bytes(len(template)),
        "defective/only_end_markers": bytes([END_MARKER]) * len(template),
    }


def main() -> None:
    template = load_telegrams(RECORDED)[TEMPLATE]
    write_telegrams(SYNTHETIC, alarm_cases(template) | reading_cases(template) | defective_cases(template))


if __name__ == "__main__":
    main()
