"""Polls the BMS through their USB adapters, each port in its own thread."""

import logging
from threading import Lock, Thread
from time import monotonic, sleep

import serial

from venus_jk_battery.measurement import Measurement, parse_measurement
from venus_jk_battery.packs import Pack, identify_pack
from venus_jk_battery.read_request import read_all_request
from venus_jk_battery.situation import Reception
from venus_jk_battery.smoothing import Seconds
from venus_jk_battery.telegram import START_MARKER

type DevicePath = str

BAUDRATE = 115200
RESPONSE_TIMEOUT: Seconds = 0.5
POLL_INTERVAL: Seconds = 1
"""New current readings appear only about every 0.7 s."""
PAUSE_AFTER_ERROR: Seconds = 2
PREAMBLE_LENGTH = len(START_MARKER) + 2

logger = logging.getLogger(__name__)


class Mailbox:
    """Hands the latest measurement of each pack to the main thread."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._receptions: dict[Pack, Reception] = {}

    def put(self, measurement: Measurement, timestamp: Seconds) -> None:
        pack = identify_pack(measurement)
        with self._lock:
            self._receptions[pack] = Reception(measurement, timestamp)

    def collect(self) -> dict[Pack, Reception]:
        with self._lock:
            return dict(self._receptions)


def start_polling(path: DevicePath, mailbox: Mailbox) -> None:
    """One thread per port, so that a hanging adapter does not hold up the others."""
    Thread(target=_poll_forever, args=(path, mailbox), name=path, daemon=True).start()


def _poll_forever(path: DevicePath, mailbox: Mailbox) -> None:
    while True:
        try:
            _poll_until_error(path, mailbox)
        except OSError as error:
            logger.warning("%s not available: %s", path, error)
        sleep(PAUSE_AFTER_ERROR)


def _poll_until_error(path: DevicePath, mailbox: Mailbox) -> None:
    with serial.Serial(
        path, BAUDRATE, timeout=RESPONSE_TIMEOUT, write_timeout=RESPONSE_TIMEOUT, exclusive=True
    ) as port:
        while True:
            poll_once(port, mailbox)
            sleep(POLL_INTERVAL)


def poll_once(port: serial.Serial, mailbox: Mailbox) -> None:
    """The timestamp is that of the request, so a delayed response does not look fresher than it is."""
    timestamp = monotonic()
    _discard_late_response(port)
    port.write(read_all_request())
    response = _read_response(port)
    try:
        mailbox.put(parse_measurement(response), timestamp)
    except ValueError as error:
        logger.warning("%s: response rejected: %s", port.port, error)


def _discard_late_response(port: serial.Serial) -> None:
    """reset_input_buffer() raises termios.error for an unplugged adapter, and that is not an OSError."""
    port.read(port.in_waiting)


def _read_response(port: serial.Serial) -> bytes:
    preamble = port.read(PREAMBLE_LENGTH)
    if len(preamble) < PREAMBLE_LENGTH or not preamble.startswith(START_MARKER):
        return preamble
    length_without_start_marker = int.from_bytes(preamble[len(START_MARKER) :], "big")
    missing_bytes = max(0, length_without_start_marker - (PREAMBLE_LENGTH - len(START_MARKER)))
    return preamble + port.read(missing_bytes)
