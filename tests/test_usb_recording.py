import pytest

pytest.importorskip("fcntl", reason="usbmon exists only on Linux")

from usb_recording import BULK_TRANSFER, DEVICE_NUMBER_POSITION, EVENT_HEADER, UsbEvent

DEVICE = 6
OUTPUT_ENDPOINT = 0x02
INPUT_ENDPOINT = 0x82


def raw_event(kind: str, endpoint: int, data: bytes, transfer_type: int = BULK_TRANSFER) -> bytes:
    header = (
        1,
        ord(kind),
        transfer_type,
        endpoint,
        DEVICE,
        1,
        0,
        0,
        1000,
        500_000,
        0,
        len(data),
        len(data),
        bytes(8),
    )
    return EVENT_HEADER.pack(*header) + data


def test_header_has_the_length_and_device_position_of_the_kernel() -> None:
    assert EVENT_HEADER.size == 48
    assert raw_event("S", OUTPUT_ENDPOINT, b"")[DEVICE_NUMBER_POSITION] == DEVICE


def test_submitted_data_is_a_request() -> None:
    event = UsbEvent.from_raw_data(raw_event("S", OUTPUT_ENDPOINT, b"\x4e\x57"))

    assert event.is_request_to_bms()
    assert not event.is_response_from_bms()
    assert (event.device, event.recorded_at, event.data) == (DEVICE, 1000.5, b"\x4e\x57")


def test_completed_read_is_a_response() -> None:
    event = UsbEvent.from_raw_data(raw_event("C", INPUT_ENDPOINT, b"\x4e\x57"))

    assert event.is_response_from_bms()
    assert not event.is_request_to_bms()


@pytest.mark.parametrize(
    "raw_data",
    [
        raw_event("C", OUTPUT_ENDPOINT, b"\x01"),
        raw_event("S", INPUT_ENDPOINT, b"\x01"),
        raw_event("C", INPUT_ENDPOINT, b""),
        raw_event("C", INPUT_ENDPOINT, b"\x01", transfer_type=1),
    ],
)
def test_everything_else_is_neither_request_nor_response(raw_data: bytes) -> None:
    event = UsbEvent.from_raw_data(raw_data)

    assert not event.is_request_to_bms()
    assert not event.is_response_from_bms()
