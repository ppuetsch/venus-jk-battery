"""Sends read requests to a BMS while the old driver keeps polling it every second.

    python3 bms_experiments.py ttyUSB2 documented > experiments.jsonl

It sends only in the pause after a complete regular response. It listens through usbmon, so the old driver
loses no data. Before each experiment the BMS must have given a regular response again, with unchanged
settings, otherwise the script aborts.
"""

import json
import os
import sys
import time

import serial
from read_requests import read_field_request, read_modbus_registers_request
from usb_recording import DeviceNumber, bus_number, device_number, read_events

from venus_jk_battery.telegram import Fields, InvalidTelegramError, parse_fields

type Experiments = dict[str, bytes]

BAUDRATE = 115200
PROTOCOL_INTERVAL_SECONDS = 0.1
RESPONSE_SECONDS = 0.45
PATIENCE_SECONDS = 20.0

DOCUMENTED: Experiments = {
    "nw_state_of_charge": read_field_request(0x85),
    "nw_cell_voltages": read_field_request(0x79),
    "nw_current": read_field_request(0x84),
    "nw_charge_cold_protection": read_field_request(0xA5),
    "modbus_version": read_modbus_registers_request(1, 0x1400, 16),
    "modbus_cell_voltages": read_modbus_registers_request(1, 0x1200, 16),
    "modbus_readings": read_modbus_registers_request(1, 0x128A, 16),
}
UNDOCUMENTED: Experiments = {
    f"field_{field_id:02x}": read_field_request(field_id) for field_id in (0x88, 0x8D, *range(0xC1, 0x100))
}
EXPERIMENT_SERIES = {"documented": DOCUMENTED, "undocumented": UNDOCUMENTED}

SETTINGS = range(0x8E, 0xB6)
"""Protection limits, switches, capacity and identifiers. Without a write command they must never change."""


class Observer:
    def __init__(self, port: str) -> None:
        self._device: DeviceNumber = device_number(port)
        self._usbmon = os.open(f"/dev/usbmon{bus_number(port)}", os.O_RDONLY)

    def wait_for_regular_response(self) -> bytes:
        """Only considers requests from now on, because the buffer may still hold outdated telegrams."""
        start = time.time()
        response = b""
        request_is_new = False
        for event in read_events(self._usbmon, frozenset({self._device}), time.monotonic() + PATIENCE_SECONDS):
            if event.is_request_to_bms():
                response = b""
                request_is_new = event.recorded_at >= start
            elif event.is_response_from_bms() and request_is_new:
                response += event.data
                if is_regular(response):
                    return response
        raise SystemExit("Aborted: no more regular responses from the BMS")

    def collect_response(self, own_request: bytes, duration: float = RESPONSE_SECONDS) -> bytes:
        """Ends early as soon as the old driver asks again, so that nothing gets mixed up."""
        response = b""
        end = time.monotonic() + duration
        for event in read_events(self._usbmon, frozenset({self._device}), end):
            if event.is_request_to_bms() and event.data != own_request:
                break
            if event.is_response_from_bms():
                response += event.data
        return response


def is_regular(response: bytes) -> bool:
    """Acknowledgements and single-field responses are valid telegrams too, but contain only one field."""
    try:
        return parse_fields(response).keys() >= set(SETTINGS)
    except InvalidTelegramError:
        return False


def settings(telegram: bytes) -> Fields:
    return {field_id: value for field_id, value in parse_fields(telegram).items() if field_id in SETTINGS}


def wait_for_unchanged_settings(observer: Observer, initial_settings: Fields) -> None:
    if settings(observer.wait_for_regular_response()) != initial_settings:
        raise SystemExit("Aborted: the settings of the BMS have changed")


def run_experiments(observer: Observer, interface: serial.Serial, experiments: Experiments) -> None:
    initial_settings = settings(observer.wait_for_regular_response())
    for name, request in experiments.items():
        time.sleep(PROTOCOL_INTERVAL_SECONDS)
        interface.write(request)
        response = observer.collect_response(request)
        print(json.dumps({"experiment": name, "request": request.hex(), "response": response.hex()}), flush=True)
        wait_for_unchanged_settings(observer, initial_settings)


def main() -> None:
    port, series_name = sys.argv[1:]
    with serial.Serial(f"/dev/{port}", baudrate=BAUDRATE, timeout=0) as interface:
        run_experiments(Observer(port), interface, EXPERIMENT_SERIES[series_name])
    print("The BMS still responds regularly, the settings are unchanged.", file=sys.stderr)


if __name__ == "__main__":
    main()
