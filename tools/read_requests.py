"""Builds read requests for the two documented protocols of the JK BMS.

There are deliberately no write commands here. The field IDs 0xBB to 0xBF trigger a restart, a factory reset
and a firmware update and are therefore rejected even for reading.
"""

from venus_jk_battery.read_request import nw_request
from venus_jk_battery.telegram import FieldId

READ_SINGLE_FIELD = 0x03
DANGEROUS_FIELD_IDS = range(0xBB, 0xC0)

MODBUS_READ_REGISTERS = 0x03
MODBUS_CRC_POLYNOMIAL = 0xA001


def read_field_request(field_id: FieldId) -> bytes:
    if field_id in DANGEROUS_FIELD_IDS:
        raise ValueError(f"field ID 0x{field_id:02x} triggers an action in the BMS")
    return nw_request(READ_SINGLE_FIELD, field_id)


def modbus_crc(content: bytes) -> bytes:
    remainder = 0xFFFF
    for byte in content:
        remainder ^= byte
        for _ in range(8):
            remainder = (remainder >> 1) ^ MODBUS_CRC_POLYNOMIAL if remainder & 1 else remainder >> 1
    return remainder.to_bytes(2, "little")


def read_modbus_registers_request(address: int, register: int, count: int) -> bytes:
    header = bytes([address, MODBUS_READ_REGISTERS])
    content = header + register.to_bytes(2, "big") + count.to_bytes(2, "big")
    return content + modbus_crc(content)
