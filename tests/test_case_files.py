"""Guards the checked-in test data: nothing private, and a reference value for every case."""

import json

import pytest
from anonymize_recording import PRIVATE_FIELDS, pack_name
from case_files import RECORDED, REFERENCE, SYNTHETIC, load_telegrams

from venus_jk_battery.telegram import parse_fields

RECORDED_TELEGRAMS = load_telegrams(RECORDED)
SYNTHETIC_TELEGRAMS = load_telegrams(SYNTHETIC)
VALID = RECORDED_TELEGRAMS | {
    case: telegram for case, telegram in SYNTHETIC_TELEGRAMS.items() if not case.startswith("defective/")
}
REFERENCE_VALUES = {
    row["case"]: row["values"] for row in map(json.loads, REFERENCE.read_text(encoding="utf-8").splitlines())
}


@pytest.mark.parametrize("case", VALID)
def test_private_fields_are_replaced(case: str) -> None:
    fields = parse_fields(VALID[case])

    assert {field_id: fields[field_id] for field_id in PRIVATE_FIELDS} == PRIVATE_FIELDS


def test_all_three_packs_are_recorded() -> None:
    assert {pack_name(telegram) for telegram in RECORDED_TELEGRAMS.values()} == {"old_lf304", "new_lf304", "new_mb31"}


def test_reference_contains_exactly_the_cases() -> None:
    assert list(REFERENCE_VALUES) == [*RECORDED_TELEGRAMS, *SYNTHETIC_TELEGRAMS]


def test_reference_rejects_exactly_the_defective_telegrams() -> None:
    rejected = {case for case, values in REFERENCE_VALUES.items() if values is None}

    assert rejected == set(SYNTHETIC_TELEGRAMS) - set(VALID)
