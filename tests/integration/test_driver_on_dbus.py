"""Starts the real driver on simulated ports and a D-Bus of its own.

Needs Linux, dbus-python, PyGObject and velib_python by Victron, see Dockerfile.
"""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from case_files import RECORDED, load_telegrams
from simulated_bms import SimulatedBms

dbus = pytest.importorskip("dbus")
pytest.importorskip("vedbus")

SERVICE = "com.victronenergy.battery.jkpacks"
MULTIPLUS = "com.victronenergy.vebus.fake"
CASES = {
    "AltLf304": "old_lf304/discharge/01",
    "NeuMb31": "new_mb31/discharge/01",
    "NeuLf304": "new_lf304/discharge/01",
}
TIMEOUT_SECONDS = 15
TIMEOUT_WITH_HANGING_BUS_SECONDS = 25
MULTIPLUS_VOLTAGE = 53.4

type PackIdentifier = str
type Process = subprocess.Popen[bytes]


@dataclass
class Installation:
    bms: dict[PackIdentifier, SimulatedBms]
    multiplus: Process = field(init=False)
    driver: Process = field(init=False)

    def __post_init__(self) -> None:
        self.multiplus = subprocess.Popen(  # noqa: S603
            [sys.executable, str(Path(__file__).with_name("fake_multiplus.py"))]
        )
        self.start_driver()

    def start_driver(self) -> None:
        ports = [str(bms.path) for bms in self.bms.values()]
        self.driver = subprocess.Popen([sys.executable, "-m", "venus_jk_battery", *ports])  # noqa: S603
        wait_until(lambda: value("/System/NrOfModulesOnline") == len(self.bms))

    def shut_down(self) -> None:
        for process in (self.driver, self.multiplus):
            process.kill()
            process.wait()


@pytest.fixture
def installation(tmp_path: Path) -> Iterator[Installation]:
    telegrams = load_telegrams(RECORDED)
    running = Installation({pack: SimulatedBms(tmp_path / pack, telegrams[case]) for pack, case in CASES.items()})
    yield running
    running.shut_down()


def call(service: str, path: str, method: str, *arguments: object) -> object:
    """The test keeps running even if it has killed its bus on purpose."""
    bus = dbus.SessionBus()
    bus.set_exit_on_disconnect(False)
    return bus.call_blocking(service, path, None, method, None, arguments)


def value(path: str) -> object:
    """None while the service is missing or does not know the value."""
    try:
        result = call(SERVICE, path, "GetValue")
    except dbus.DBusException:
        return None
    return None if isinstance(result, dbus.Array) else result


def set_multiplus_current(ampere: float) -> None:
    call(MULTIPLUS, "/Dc/0/Current", "SetValue", dbus.Double(ampere, variant_level=1))


def bus_process() -> int:
    name = "org.freedesktop.DBus"
    return int(str(call(name, "/org/freedesktop/DBus", "GetConnectionUnixProcessID", name)))


def wait_until(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + TIMEOUT_SECONDS
    while not condition():
        assert time.monotonic() < end, "status not reached in time"
        time.sleep(0.2)


def wait_for_status(pack: PackIdentifier, status: str) -> None:
    wait_until(lambda: value(f"/Packs/{pack}/State") == status)


@pytest.mark.usefixtures("installation")
def test_three_packs_appear_as_one_battery() -> None:
    assert value("/DeviceInstance") == 1
    assert value("/Connected") == 1
    assert value("/Dc/0/Voltage") == pytest.approx(53.1, abs=0.1)
    assert value("/Packs/AltLf304/Soc") == 89
    assert value("/Alarms/BmsCable") == 0


def test_silent_pack_returns(installation: Installation) -> None:
    installation.bms["NeuMb31"].responds = False
    wait_for_status("NeuMb31", "silent")
    assert value("/Alarms/BmsCable") == 1
    assert value("/Dc/0/Voltage") == MULTIPLUS_VOLTAGE

    installation.bms["NeuMb31"].responds = True
    wait_for_status("NeuMb31", "online")
    assert value("/Alarms/BmsCable") == 0


def test_two_unplugged_data_connectors_do_not_stop_the_installation(installation: Installation) -> None:
    set_multiplus_current(-60)
    installation.bms["NeuMb31"].responds = installation.bms["NeuLf304"].responds = False

    wait_for_status("NeuMb31", "silent")
    wait_for_status("NeuLf304", "silent")

    assert value("/Dc/0/Current") == -60
    assert value("/Info/MaxDischargeCurrent") == pytest.approx(100 / 0.8)
    assert value("/Info/MaxChargeCurrent") == pytest.approx(100 / 0.8 / 2)


def test_unplugged_usb_adapter_is_used_again_after_replugging(installation: Installation) -> None:
    installation.bms["AltLf304"].unplug()
    wait_for_status("AltLf304", "silent")
    assert installation.driver.poll() is None

    installation.bms["AltLf304"].plug_in()
    wait_for_status("AltLf304", "online")


def test_swapped_adapters_do_not_change_the_assignment(installation: Installation) -> None:
    old, mb31 = installation.bms["AltLf304"], installation.bms["NeuMb31"]
    old.responds = mb31.responds = False
    wait_for_status("AltLf304", "silent")
    old.response, mb31.response = mb31.response, old.response
    old.responds = mb31.responds = True

    wait_for_status("AltLf304", "online")
    wait_for_status("NeuMb31", "online")
    assert value("/Packs/AltLf304/Soc") == 89


@pytest.mark.parametrize("disturbance", ["truncated", "flipped bit", "noise", "too late"])
def test_unusable_responses_count_as_none(installation: Installation, disturbance: str) -> None:
    for bms in installation.bms.values():
        if disturbance == "too late":
            bms.delay_seconds = 0.8
        else:
            bms.response = corrupted(bms.response, disturbance)

    wait_until(lambda: value("/Alarms/BmsCable") == 2)

    assert value("/Info/MaxChargeCurrent") == 0
    assert value("/Soc") is not None


def corrupted(response: bytes, disturbance: str) -> bytes:
    if disturbance == "truncated":
        return response[:100]
    if disturbance == "flipped bit":
        return response[:50] + bytes([response[50] ^ 1]) + response[51:]
    return bytes(byte ^ 0x5A for byte in response)


def test_vanished_multiplus_service_does_not_stop_the_battery(installation: Installation) -> None:
    installation.multiplus.kill()
    installation.bms["NeuMb31"].responds = False

    wait_for_status("NeuMb31", "silent")

    assert value("/Dc/0/Voltage") == pytest.approx(53.1, abs=0.1)


def test_killed_driver_vanishes_from_the_bus_and_returns_after_restart(installation: Installation) -> None:
    """In between, Venus sees no battery at all instead of frozen values."""
    installation.driver.kill()
    installation.driver.wait()
    wait_until(lambda: value("/Connected") is None)

    installation.start_driver()

    assert value("/DeviceInstance") == 1


@pytest.mark.parametrize("failure", [signal.SIGKILL, signal.SIGSTOP], ids=["killed", "hangs"])
def test_without_a_bus_the_driver_exits(installation: Installation, failure: signal.Signals) -> None:
    """The service manager of Venus then restarts it."""
    bus = bus_process()
    os.kill(bus, failure)
    try:
        assert installation.driver.wait(TIMEOUT_WITH_HANGING_BUS_SECONDS) != 0
    finally:
        if failure is signal.SIGSTOP:
            os.kill(bus, signal.SIGCONT)
