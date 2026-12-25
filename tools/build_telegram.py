"""Builds telegrams for tests: a real template, single fields replaced, length and checksum recalculated."""

from venus_jk_battery.telegram import (
    CHECKSUM_BYTES,
    FOOTER_BYTES,
    HEADER_BYTES,
    START_MARKER,
    Fields,
    checksum,
    parse_fields,
)

TERMINAL_NUMBER_POSITION = 4


def with_replaced_fields(template: bytes, replacements: Fields) -> bytes:
    fields = parse_fields(template) | replacements
    payload = b"".join(bytes([field_id]) + value for field_id, value in fields.items())
    rest_of_header = template[TERMINAL_NUMBER_POSITION:HEADER_BYTES]
    footer = template[-FOOTER_BYTES:-CHECKSUM_BYTES]
    length = 2 + len(rest_of_header) + len(payload) + FOOTER_BYTES
    content = START_MARKER + length.to_bytes(2, "big") + rest_of_header + payload + footer
    return content + checksum(content)
