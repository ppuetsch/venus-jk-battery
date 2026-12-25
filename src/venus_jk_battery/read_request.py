"""The one request the driver sends to a BMS. It only reads and never writes."""

from venus_jk_battery.telegram import END_MARKER, START_MARKER, FieldId, checksum

READ_ALL = 0x06
SOURCE_HOST = 0x03
REQUEST = 0x00
ALL_FIELDS: FieldId = 0x00


def nw_request(command: int, field_id: FieldId) -> bytes:
    body = bytes(4) + bytes([command, SOURCE_HOST, REQUEST, field_id]) + bytes(4) + bytes([END_MARKER])
    length = 2 + len(body) + 4
    content = START_MARKER + length.to_bytes(2, "big") + body
    return content + checksum(content)


def read_all_request() -> bytes:
    return nw_request(READ_ALL, ALL_FIELDS)
