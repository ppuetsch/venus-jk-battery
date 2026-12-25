"""Connection to the D-Bus of Venus OS: read the MultiPlus, publish the battery."""

import os
import sys
from pathlib import Path

import dbus

from venus_jk_battery.dbus_values import Values
from venus_jk_battery.situation import VictronValues
from venus_jk_battery.smoothing import Seconds

sys.path.insert(1, "/opt/victronenergy/dbus-systemcalc-py/ext/velib_python")
from vedbus import VeDbusService

SERVICE_NAME = "com.victronenergy.battery.jkpacks"
DEVICE_INSTANCE = 1
"""The same as the pack whose limits Venus applied before. That keeps the BmsInstance setting valid."""
PRODUCT_NUMBER = 0xBA77
"""Unknown to Venus, which therefore applies no special rules of other battery manufacturers."""
RUNNING = 9

MULTIPLUS_PREFIX = "com.victronenergy.vebus."
RESPONSE_TIMEOUT: Seconds = 1


def connect_bus() -> dbus.bus.BusConnection:
    """Tests run a bus of their own, the GX device always uses the system bus."""
    return dbus.SessionBus() if "DBUS_SESSION_BUS_ADDRESS" in os.environ else dbus.SystemBus()


class MultiPlus:
    """Queries afresh each time. A remembered value would hide a hanging MultiPlus service."""

    def __init__(self, bus: dbus.bus.BusConnection) -> None:
        self._bus = bus

    def read(self) -> VictronValues:
        return VictronValues(voltage=self._value("/Dc/0/Voltage"), current=self._value("/Dc/0/Current"))

    def _value(self, path: str) -> float | None:
        try:
            service = next(name for name in self._bus.list_names() if name.startswith(MULTIPLUS_PREFIX))
            value = self._bus.call_blocking(service, path, None, "GetValue", "", [], timeout=RESPONSE_TIMEOUT)
            return float(value)
        except (StopIteration, dbus.DBusException, TypeError, ValueError):
            return None


class BatteryService:
    def __init__(self, bus: dbus.bus.BusConnection, values: Values) -> None:
        self._service = VeDbusService(SERVICE_NAME, bus, register=False)
        self._add_static_paths()
        for path, value in values.items():
            self._service.add_path(path, value)
        self._service.register()

    def _add_static_paths(self) -> None:
        self._service.add_mandatory_paths(
            processname=str(Path(__file__).parent),
            processversion=f"Python {sys.version.split()[0]}",
            connection="3 x USB",
            deviceinstance=DEVICE_INSTANCE,
            productid=PRODUCT_NUMBER,
            productname="JK packs",
            firmwareversion="0.0.0",
            hardwareversion=None,
            connected=1,
        )
        self._service.add_path("/CustomName", "JK packs")
        self._service.add_path("/State", RUNNING)
        self._service.add_path("/ErrorCode", 0)

    def publish(self, values: Values) -> None:
        with self._service as batch:
            for path, value in values.items():
                batch[path] = value
