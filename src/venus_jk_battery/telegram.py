"""Frame, checksum and field layout of a JK BMS response to "read all data".

Layout: 11 bytes of header (start marker, length, terminal number, command, source, kind), then the fields,
each with an ID and its value, and finally 9 bytes of footer (record number, end marker, checksum).
"""

type FieldId = int
type Fields = dict[FieldId, bytes]

START_MARKER = b"\x4e\x57"
END_MARKER = 0x68
HEADER_BYTES = 11
FOOTER_BYTES = 9
CHECKSUM_BYTES = 4
END_MARKER_POSITION = -(CHECKSUM_BYTES + 1)

CELL_VOLTAGES = 0x79
FIELD_LENGTHS: dict[FieldId, int] = {
    **dict.fromkeys((0x85, 0x86, 0x9D, 0xA9, 0xAB, 0xAC, 0xAE, 0xAF, 0xB1, 0xB3, 0xB8, 0xC0), 1),
    **dict.fromkeys((0x80, 0x81, 0x82, 0x83, 0x84, 0x87, 0x8A, 0x8B, 0x8C, 0xAD, 0xB0), 2),
    **dict.fromkeys(range(0x8E, 0x9D), 2),
    **dict.fromkeys(range(0x9E, 0xA9), 2),
    **dict.fromkeys((0x89, 0xAA, 0xB5, 0xB6, 0xB9), 4),
    0xB2: 10,
    0xB4: 8,
    0xB7: 15,
    0xBA: 24,
}


class InvalidTelegramError(ValueError):
    """The telegram is truncated, corrupted or contains unknown fields."""


def checksum(content: bytes) -> bytes:
    """The BMS add up all bytes and send only the lower 16 bits, the upper two bytes stay 0."""
    return (sum(content) & 0xFFFF).to_bytes(CHECKSUM_BYTES, "big")


def check_frame(telegram: bytes) -> None:
    if len(telegram) < HEADER_BYTES + FOOTER_BYTES:
        raise InvalidTelegramError(f"only {len(telegram)} bytes")
    if not telegram.startswith(START_MARKER):
        raise InvalidTelegramError("start marker missing")
    if int.from_bytes(telegram[2:4], "big") != len(telegram) - len(START_MARKER):
        raise InvalidTelegramError("length does not match")
    if telegram[END_MARKER_POSITION] != END_MARKER:
        raise InvalidTelegramError("end marker missing")
    if telegram[-CHECKSUM_BYTES:] != checksum(telegram[:-CHECKSUM_BYTES]):
        raise InvalidTelegramError("wrong checksum")


def parse_fields(telegram: bytes) -> Fields:
    check_frame(telegram)
    return _split_fields(telegram[HEADER_BYTES:-FOOTER_BYTES])


def _split_fields(payload: bytes) -> Fields:
    fields: Fields = {}
    position = 0
    while position < len(payload):
        field_id = payload[position]
        end = position + 1 + _value_length(payload, position)
        if end > len(payload):
            raise InvalidTelegramError(f"field 0x{field_id:02x} is truncated")
        fields[field_id] = payload[position + 1 : end]
        position = end
    return fields


def _value_length(payload: bytes, position: int) -> int:
    """Only the cell voltage field has a variable length, given in its first byte."""
    field_id = payload[position]
    if field_id == CELL_VOLTAGES and position + 1 < len(payload):
        return 1 + payload[position + 1]
    if field_id not in FIELD_LENGTHS:
        raise InvalidTelegramError(f"unknown field 0x{field_id:02x}")
    return FIELD_LENGTHS[field_id]
