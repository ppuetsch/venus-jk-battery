import pytest
from read_requests import DANGEROUS_FIELD_IDS, modbus_crc, read_field_request, read_modbus_registers_request

from venus_jk_battery.read_request import read_all_request

REQUEST_OF_THE_OLD_DRIVER = bytes.fromhex("4e5700130000000006030000000000006800000129")
MODBUS_EXAMPLE_FROM_MANUFACTURER_DOCS = bytes.fromhex("010300050002d40a")


def test_read_all_equals_the_request_of_the_old_driver() -> None:
    assert read_all_request() == REQUEST_OF_THE_OLD_DRIVER


def test_reading_a_field_uses_the_read_command_and_the_field_id() -> None:
    assert read_field_request(0x85)[8:12] == bytes([0x03, 0x03, 0x00, 0x85])


@pytest.mark.parametrize("field_id", DANGEROUS_FIELD_IDS)
def test_field_ids_with_side_effects_are_rejected(field_id: int) -> None:
    with pytest.raises(ValueError, match="triggers an action"):
        read_field_request(field_id)


def test_modbus_request_equals_the_example_in_the_manufacturer_docs() -> None:
    assert read_modbus_registers_request(1, 5, 2) == MODBUS_EXAMPLE_FROM_MANUFACTURER_DOCS


def test_modbus_crc_over_a_response_in_the_manufacturer_docs() -> None:
    assert modbus_crc(bytes.fromhex("01030411223344")) == bytes.fromhex("4bc6")
