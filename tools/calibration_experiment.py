"""Measures pack currents and Victron current while charging, first with all packs, then without one at a time.

    python3 calibration_experiment.py --board 192.0.2.1 ttyUSB2=aa:bb:.. ttyUSB1=aa:bb:.. > measurement.jsonl

Runs on the Venus device. Packs are disconnected through the firmware in ble_receiver, charging uses the grid
setpoint with forced absorption. The script restores setpoint, float and packs in any case. A pack that Venus
uses as the controlling BMS must not be disconnected, because its charge block stops the charging of all packs.
"""

import argparse
import http.client
import json
import signal
import sys
import time
from collections.abc import Callable
from types import FrameType

import dbus

type Port = str
type BleAddress = str
type Reading = float | None

PACKS: tuple[Port, ...] = ("ttyUSB1", "ttyUSB2", "ttyUSB3")
MULTIPLUS = "com.victronenergy.vebus.ttyUSB0"
VENUS_SETTINGS = "com.victronenergy.settings"
GRID_SETPOINT = "/Settings/CGwacs/AcPowerSetPoint"
SET_CHARGE_PHASE = "/VebusSetChargeState"
FORCE_ABSORPTION = 2
FORCE_FLOAT = 3

CHARGE_POWER_WATT = 4500.0
SETTLING_SECONDS = 40
MEASURING_SECONDS = 120
LOW_CURRENT_AMPERE = 20.0
PATIENCE_SECONDS = 45
RADIO_TIMEOUT_SECONDS = 100
RECONNECT_ATTEMPTS = 5

MAX_PACK_CURRENT_AMPERE = 110.0
MAX_CELL_VOLTAGE_VOLT = 3.46


class ExperimentAbortedError(RuntimeError):
    """A limit was violated or a switching operation was not confirmed."""


class Venus:
    def __init__(self) -> None:
        self._bus = dbus.SystemBus()

    def read(self, service: str, path: str) -> Reading:
        try:
            value = self._bus.get_object(service, path, introspect=False).GetValue()
            return float(value)
        except (dbus.DBusException, TypeError, ValueError):
            return None

    def set_grid_setpoint(self, watt: float) -> None:
        self._set(VENUS_SETTINGS, GRID_SETPOINT, dbus.Double(watt, variant_level=1))

    def set_charge_phase(self, phase: int) -> None:
        self._set(MULTIPLUS, SET_CHARGE_PHASE, dbus.Int32(phase, variant_level=1))

    def pack_value(self, port: Port, path: str) -> Reading:
        return self.read(f"com.victronenergy.battery.{port}", path)

    def _set(self, service: str, path: str, value: object) -> None:
        self._bus.get_object(service, path, introspect=False).SetValue(value)


class SwitchBoard:
    def __init__(self, host: str) -> None:
        self._host = host

    def disconnect(self, address: BleAddress) -> None:
        self._call("disconnect", address)

    def reconnect(self, address: BleAddress) -> None:
        self._call("reconnect", address)

    def _call(self, action: str, address: BleAddress) -> None:
        connection = http.client.HTTPConnection(self._host, timeout=RADIO_TIMEOUT_SECONDS)
        try:
            connection.request("POST", f"/{action}?address={address}", body=b"")
            status = connection.getresponse().status
            log(f"Board: {action}, HTTP {status}")
        except (OSError, http.client.HTTPException) as error:
            log(f"Board: {action} failed, {error}")
        finally:
            connection.close()


def log(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {text}", file=sys.stderr, flush=True)


def wait_until(condition: Callable[[], bool], patience: float = PATIENCE_SECONDS) -> bool:
    end = time.monotonic() + patience
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(1)
    return False


def is_disconnected(venus: Venus, port: Port) -> bool:
    return [venus.pack_value(port, path) for path in ("/Io/AllowToCharge", "/Io/AllowToDischarge")] == [0, 0]


def is_connected(venus: Venus, port: Port) -> bool:
    return [venus.pack_value(port, path) for path in ("/Io/AllowToCharge", "/Io/AllowToDischarge")] == [1, 1]


def has_low_current(venus: Venus) -> bool:
    current = venus.read(MULTIPLUS, "/Dc/0/Current")
    return current is not None and abs(current) < LOW_CURRENT_AMPERE


def check_limits(venus: Venus) -> None:
    for port in PACKS:
        current = venus.pack_value(port, "/Dc/0/Current")
        cell_voltage = venus.pack_value(port, "/System/MaxCellVoltage")
        if current is None or cell_voltage is None:
            raise ExperimentAbortedError(f"{port} provides no values")
        if abs(current) > MAX_PACK_CURRENT_AMPERE or cell_voltage > MAX_CELL_VOLTAGE_VOLT:
            raise ExperimentAbortedError(f"{port}: {current} A, highest cell {cell_voltage} V")


def print_readings(venus: Venus, situation: str, settled: bool) -> None:
    row = {
        "time": time.time(),
        "situation": situation,
        "settled": settled,
        "victron_current": venus.read(MULTIPLUS, "/Dc/0/Current"),
        "victron_voltage": venus.read(MULTIPLUS, "/Dc/0/Voltage"),
        "charge_phase": venus.read(MULTIPLUS, "/VebusChargeState"),
        "pack_currents": {port: venus.pack_value(port, "/Dc/0/Current") for port in PACKS},
        "pack_voltages": {port: venus.pack_value(port, "/Dc/0/Voltage") for port in PACKS},
    }
    print(json.dumps(row), flush=True)


def charge_and_measure(venus: Venus, situation: str) -> None:
    log(f"Charging, {situation}")
    venus.set_grid_setpoint(CHARGE_POWER_WATT)
    start = time.monotonic()
    while (elapsed := time.monotonic() - start) < SETTLING_SECONDS + MEASURING_SECONDS:
        check_limits(venus)
        print_readings(venus, situation, elapsed >= SETTLING_SECONDS)
        time.sleep(1)


def reduce_current(venus: Venus, setpoint: float) -> None:
    venus.set_grid_setpoint(setpoint)
    if not wait_until(lambda: has_low_current(venus)):
        log("Current does not fall below the limit, switching anyway")


def reconnect_safely(venus: Venus, board: SwitchBoard, port: Port, address: BleAddress) -> None:
    for _ in range(RECONNECT_ATTEMPTS):
        board.reconnect(address)
        if wait_until(lambda: is_connected(venus, port), patience=10):
            log(f"{port} is connected again")
            return
    raise ExperimentAbortedError(f"{port} could not be reconnected, the board retries by itself after eight minutes")


def measure_without_pack(venus: Venus, board: SwitchBoard, port: Port, address: BleAddress, setpoint: float) -> None:
    reduce_current(venus, setpoint)
    try:
        board.disconnect(address)
        if not wait_until(lambda: is_disconnected(venus, port), patience=10):
            raise ExperimentAbortedError(f"{port} did not disconnect")
        log(f"{port} is disconnected")
        charge_and_measure(venus, f"without {port}")
    finally:
        reduce_current(venus, setpoint)
        reconnect_safely(venus, board, port, address)


def abort_signal(_signal: int, _frame: FrameType | None) -> None:
    raise ExperimentAbortedError("terminated from outside")


def pack_with_address(text: str) -> tuple[Port, BleAddress]:
    port, address = text.split("=")
    return port, address


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--board", required=True)
    parser.add_argument("packs", nargs="+", type=pack_with_address, help="port=BLE address")
    arguments = parser.parse_args()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, abort_signal)
    venus, board = Venus(), SwitchBoard(arguments.board)
    setpoint = venus.read(VENUS_SETTINGS, GRID_SETPOINT)
    if setpoint is None or not all(is_connected(venus, port) for port in PACKS):
        raise SystemExit("Aborted: initial state unclear, nothing was changed")
    try:
        venus.set_charge_phase(FORCE_ABSORPTION)
        charge_and_measure(venus, "all packs")
        for port, address in arguments.packs:
            measure_without_pack(venus, board, port, address, setpoint)
    finally:
        venus.set_grid_setpoint(setpoint)
        venus.set_charge_phase(FORCE_FLOAT)
        log("Setpoint and float restored")


if __name__ == "__main__":
    main()
