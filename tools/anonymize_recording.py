"""Turns recordings of usb_recording.py into test cases that may enter the public repository.

    python tools/anonymize_recording.py discharge=recordings/discharge.jsonl

The name before the equals sign describes the situation of the installation and becomes part of the case names.
Corrupted telegrams are only counted, because their private fields cannot be located reliably.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from build_telegram import with_replaced_fields
from case_files import RECORDED, Telegrams, write_telegrams

from venus_jk_battery.telegram import Fields, InvalidTelegramError, parse_fields

CASES_PER_PACK_AND_SITUATION = 12

OPERATING_MINUTES = 0xB6
PRIVATE_FIELDS: Fields = {
    0xB2: b"0000".ljust(10, b"\x00"),  # password for changing parameters
    0xB4: b"Input Us",  # user field, factory setting
    OPERATING_MINUTES: (1_000_000).to_bytes(4, "big"),
    0xBA: b"Input Userdata".ljust(24, b"\x00"),  # user field with the serial number appended
}

MANUFACTURE_DATE = 0xB5
CAPACITY = 0xAA
PACK_NAMES = {(b"22", 304): "old_lf304", (b"24", 304): "new_lf304", (b"24", 310): "new_mb31"}


def responses_per_port(recording: Path) -> dict[str, list[bytes]]:
    """A response consists of all packets between two requests. The first and last of each port may be truncated,
    because the recording starts and ends in the middle of operation."""
    responses: dict[str, list[bytes]] = defaultdict(lambda: [b""])
    for row in map(json.loads, recording.read_text(encoding="utf-8").splitlines()):
        if row["direction"] == "request":
            responses[row["port"]].append(b"")
        else:
            responses[row["port"]][-1] += bytes.fromhex(row["data"])
    return {port: entries[1:-1] for port, entries in responses.items()}


def is_valid(telegram: bytes) -> bool:
    try:
        parse_fields(telegram)
    except InvalidTelegramError:
        return False
    return True


def pack_name(telegram: bytes) -> str:
    fields = parse_fields(telegram)
    return PACK_NAMES[fields[MANUFACTURE_DATE][:2], int.from_bytes(fields[CAPACITY], "big")]


def evenly_spaced_selection(telegrams: list[bytes]) -> list[bytes]:
    step = max(1, len(telegrams) // CASES_PER_PACK_AND_SITUATION)
    return telegrams[::step][:CASES_PER_PACK_AND_SITUATION]


def cases_from_recording(situation: str, recording: Path) -> Telegrams:
    cases: Telegrams = {}
    for port, responses in responses_per_port(recording).items():
        valid = [response for response in responses if is_valid(response)]
        print(f"{situation}, {port}: {len(valid)} valid, {len(responses) - len(valid)} corrupted")
        for number, telegram in enumerate(evenly_spaced_selection(valid), start=1):
            cases[f"{pack_name(telegram)}/{situation}/{number:02}"] = with_replaced_fields(telegram, PRIVATE_FIELDS)
    return cases


def main() -> None:
    cases: Telegrams = {}
    for argument in sys.argv[1:]:
        situation, path = argument.split("=", maxsplit=1)
        cases |= cases_from_recording(situation, Path(path))
    write_telegrams(RECORDED, cases)


if __name__ == "__main__":
    main()
