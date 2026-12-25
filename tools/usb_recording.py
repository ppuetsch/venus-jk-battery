"""Passively records the traffic of the BMS adapters through usbmon while another driver uses them.

The running driver is neither stopped nor restarted, and nothing is sent to the BMS. The script only needs the
standard library and does not have to be installed:

    ssh root@venus 'nice -n 19 python3 - --duration 60 ttyUSB1 ttyUSB2' < usb_recording.py > raw.jsonl

On a Raspberry Pi the network card is attached to the same bus. Traffic of other devices is therefore dropped
at once and never printed.
"""

import argparse
import fcntl
import json
import os
import select
import struct
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

type DeviceNumber = int
type PortName = str

EVENT_HEADER = struct.Struct("<QBBBBHbbqiiII8s")
"""struct mon_bin_hdr from Documentation/usb/usbmon.rst, 48 bytes as returned by read()."""

STATISTICS = struct.Struct("<II")
IOCTL_READ_STATISTICS = 0x80089203
IOCTL_SET_BUFFER_SIZE = 0x9204
BUFFER_SIZE_BYTES = 1024 * 1024
LARGEST_EVENT_BYTES = 256 * 1024
DEVICE_NUMBER_POSITION = 11

BULK_TRANSFER = 3
DIRECTION_TO_HOST = 0x80
EVENT_SUBMITTED = ord("S")
EVENT_COMPLETED = ord("C")

WAIT_SECONDS = 1.0


@dataclass(frozen=True)
class UsbEvent:
    kind: int
    transfer_type: int
    endpoint: int
    device: DeviceNumber
    recorded_at: float
    data: bytes

    @classmethod
    def from_raw_data(cls, raw_data: bytes) -> "UsbEvent":
        header = EVENT_HEADER.unpack_from(raw_data)
        _, kind, transfer_type, endpoint, device, _, _, _, seconds, microseconds, _, _, length, _ = header
        data = raw_data[EVENT_HEADER.size : EVENT_HEADER.size + length]
        return cls(kind, transfer_type, endpoint, device, seconds + microseconds / 1e6, data)

    def is_request_to_bms(self) -> bool:
        return self._is_bulk_with_data() and self.kind == EVENT_SUBMITTED and not self._goes_to_host()

    def is_response_from_bms(self) -> bool:
        return self._is_bulk_with_data() and self.kind == EVENT_COMPLETED and self._goes_to_host()

    def _is_bulk_with_data(self) -> bool:
        return self.transfer_type == BULK_TRANSFER and len(self.data) > 0

    def _goes_to_host(self) -> bool:
        return bool(self.endpoint & DIRECTION_TO_HOST)


def usb_device_of_port(port: PortName) -> Path:
    """Climbs in sysfs from the serial port to the USB device, which knows bus and device number."""
    path = Path(f"/sys/class/tty/{port}/device").resolve(strict=True)
    return next(candidate for candidate in path.parents if (candidate / "devnum").exists())


def bus_number(port: PortName) -> int:
    return int((usb_device_of_port(port) / "busnum").read_text())


def device_number(port: PortName) -> DeviceNumber:
    return int((usb_device_of_port(port) / "devnum").read_text())


def common_bus(ports: list[PortName]) -> int:
    buses = {bus_number(port) for port in ports}
    if len(buses) != 1:
        raise SystemExit(f"The ports are on different USB buses: {buses}")
    return buses.pop()


def read_events(usbmon: int, devices: frozenset[DeviceNumber], end: float) -> Iterator[UsbEvent]:
    """Other devices are dropped before decoding, which saves a lot of CPU time on the Raspberry Pi."""
    while (time_left := end - time.monotonic()) > 0:
        readable, _, _ = select.select([usbmon], [], [], min(time_left, WAIT_SECONDS))
        if readable:
            raw_data = os.read(usbmon, LARGEST_EVENT_BYTES)
            if raw_data[DEVICE_NUMBER_POSITION] in devices:
                yield UsbEvent.from_raw_data(raw_data)


def to_row(event: UsbEvent, port: PortName) -> str:
    direction = "request" if event.is_request_to_bms() else "response"
    return json.dumps({"time": event.recorded_at, "port": port, "direction": direction, "data": event.data.hex()})


def record(usbmon: int, ports: list[PortName], end: float) -> None:
    port_by_device = {device_number(port): port for port in ports}
    for event in read_events(usbmon, frozenset(port_by_device), end):
        if event.is_request_to_bms() or event.is_response_from_bms():
            print(to_row(event, port_by_device[event.device]), flush=True)


def lost_events(usbmon: int) -> int:
    response = fcntl.ioctl(usbmon, IOCTL_READ_STATISTICS, bytes(STATISTICS.size))
    _, lost = STATISTICS.unpack(response)
    return int(lost)


def report_overhead(usbmon: int, duration: float) -> None:
    cpu_time = sum(os.times()[:2])
    print(
        f"lost events: {lost_events(usbmon)}, CPU load: {100 * cpu_time / duration:.1f} %",
        file=sys.stderr,
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ports", nargs="+", help="port names without /dev/, e.g. ttyUSB1")
    parser.add_argument("--duration", type=float, required=True, help="seconds until it ends by itself")
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    usbmon = os.open(f"/dev/usbmon{common_bus(arguments.ports)}", os.O_RDONLY)
    try:
        fcntl.ioctl(usbmon, IOCTL_SET_BUFFER_SIZE, BUFFER_SIZE_BYTES)
        record(usbmon, arguments.ports, time.monotonic() + arguments.duration)
        report_overhead(usbmon, arguments.duration)
    finally:
        os.close(usbmon)


if __name__ == "__main__":
    main()
