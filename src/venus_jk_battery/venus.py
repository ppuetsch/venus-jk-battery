"""Verbindung zum D-Bus von Venus OS: MultiPlus lesen, Batterie melden."""

import os
import sys
from pathlib import Path

import dbus

from venus_jk_battery.dbus_werte import Werte
from venus_jk_battery.glaettung import Sekunden
from venus_jk_battery.lage import Victronwerte

sys.path.insert(1, "/opt/victronenergy/dbus-systemcalc-py/ext/velib_python")
from vedbus import VeDbusService

DIENSTNAME = "com.victronenergy.battery.jkpacks"
GERAETEINSTANZ = 1
"""Wie bisher das Pack, dessen Grenzen Venus anwendet. So bleibt die Einstellung BmsInstance gültig."""
PRODUKTNUMMER = 0xBA77
"""Unbekannt für Venus, das deshalb keine Sonderregeln anderer Batteriehersteller anwendet."""
LAEUFT = 9

PRAEFIX_MULTIPLUS = "com.victronenergy.vebus."
ANTWORTFRIST: Sekunden = 1


def bus_verbinden() -> dbus.bus.BusConnection:
    """In Tests läuft ein eigener Bus, auf dem GX-Gerät immer der Systembus."""
    return dbus.SessionBus() if "DBUS_SESSION_BUS_ADDRESS" in os.environ else dbus.SystemBus()


class MultiPlus:
    """Fragt jedes Mal neu ab. Ein gemerkter Wert würde einen hängenden MultiPlus-Dienst verdecken."""

    def __init__(self, bus: dbus.bus.BusConnection) -> None:
        self._bus = bus

    def lesen(self) -> Victronwerte:
        return Victronwerte(spannung=self._wert("/Dc/0/Voltage"), strom=self._wert("/Dc/0/Current"))

    def _wert(self, pfad: str) -> float | None:
        try:
            dienst = next(name for name in self._bus.list_names() if name.startswith(PRAEFIX_MULTIPLUS))
            wert = self._bus.call_blocking(dienst, pfad, None, "GetValue", "", [], timeout=ANTWORTFRIST)
            return float(wert)
        except (StopIteration, dbus.DBusException, TypeError, ValueError):
            return None


class Batteriedienst:
    def __init__(self, bus: dbus.bus.BusConnection, werte: Werte) -> None:
        self._dienst = VeDbusService(DIENSTNAME, bus, register=False)
        self._feste_pfade_anlegen()
        for pfad, wert in werte.items():
            self._dienst.add_path(pfad, wert)
        self._dienst.register()

    def _feste_pfade_anlegen(self) -> None:
        self._dienst.add_mandatory_paths(
            processname=str(Path(__file__).parent),
            processversion=f"Python {sys.version.split()[0]}",
            connection="3 x USB",
            deviceinstance=GERAETEINSTANZ,
            productid=PRODUKTNUMMER,
            productname="JK packs",
            firmwareversion="0.0.0",
            hardwareversion=None,
            connected=1,
        )
        self._dienst.add_path("/CustomName", "JK packs")
        self._dienst.add_path("/State", LAEUFT)
        self._dienst.add_path("/ErrorCode", 0)

    def melden(self, werte: Werte) -> None:
        with self._dienst as sammelmeldung:
            for pfad, wert in werte.items():
                sammelmeldung[pfad] = wert
