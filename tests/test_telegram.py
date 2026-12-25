import pytest
from build_telegram import with_replaced_fields
from case_files import RECORDED, SYNTHETIC, load_telegrams
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.telegram import CELL_VOLTAGES, InvalidTelegramError, parse_fields

RECORDED_TELEGRAMS = load_telegrams(RECORDED)
SYNTHETIC_TELEGRAMS = load_telegrams(SYNTHETIC)
EXAMPLE = next(iter(RECORDED_TELEGRAMS.values()))
STATE_OF_CHARGE = 0x85
UNKNOWN_FIELD_ID = 0x01


@pytest.mark.parametrize("case", RECORDED_TELEGRAMS)
def test_recorded_telegram_has_16_cells_and_survives_rebuilding(case: str) -> None:
    telegram = RECORDED_TELEGRAMS[case]

    assert parse_fields(telegram)[CELL_VOLTAGES][0] == 16 * 3
    assert with_replaced_fields(telegram, {}) == telegram


@pytest.mark.parametrize("case", [case for case in SYNTHETIC_TELEGRAMS if case.startswith("defective/")])
def test_defective_telegram_is_rejected(case: str) -> None:
    with pytest.raises(InvalidTelegramError):
        parse_fields(SYNTHETIC_TELEGRAMS[case])


@given(position=st.integers(0, len(EXAMPLE) - 1), bit=st.integers(0, 7))
def test_every_single_flipped_bit_is_detected(position: int, bit: int) -> None:
    corrupted = bytearray(EXAMPLE)
    corrupted[position] ^= 1 << bit

    with pytest.raises(InvalidTelegramError):
        parse_fields(bytes(corrupted))


@given(length=st.integers(0, len(EXAMPLE) - 1))
def test_every_truncated_telegram_is_detected(length: int) -> None:
    with pytest.raises(InvalidTelegramError):
        parse_fields(EXAMPLE[:length])


def test_unknown_field_is_rejected_despite_valid_checksum() -> None:
    with pytest.raises(InvalidTelegramError, match="unknown field 0x01"):
        parse_fields(with_replaced_fields(EXAMPLE, {UNKNOWN_FIELD_ID: b"\x00"}))


def test_truncated_last_field_is_rejected_despite_valid_checksum() -> None:
    last_field = list(parse_fields(EXAMPLE))[-1]

    with pytest.raises(InvalidTelegramError, match="truncated"):
        parse_fields(with_replaced_fields(EXAMPLE, {last_field: b""}))


def test_replaced_field_changes_only_this_field() -> None:
    changed = with_replaced_fields(EXAMPLE, {STATE_OF_CHARGE: b"\x2a"})

    assert parse_fields(changed) == parse_fields(EXAMPLE) | {STATE_OF_CHARGE: b"\x2a"}
