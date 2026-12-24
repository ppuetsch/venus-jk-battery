"""Startet den Treiber: python -m venus_jk_battery <Anschluss> <Anschluss> <Anschluss>"""

import logging
import os
import sys
import threading
import traceback
from collections.abc import Callable
from time import monotonic

from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from venus_jk_battery.anschluss import Geraetepfad, Postfach, abfrage_starten
from venus_jk_battery.batterie import Batterie
from venus_jk_battery.dbus_werte import dbus_werte
from venus_jk_battery.venus import Batteriedienst, MultiPlus, bus_verbinden

TAKT_MILLISEKUNDEN = 1000


class Treiber:
    def __init__(self, postfach: Postfach) -> None:
        self._bus = bus_verbinden()
        self._postfach = postfach
        self._multiplus = MultiPlus(self._bus)
        self._batterie = Batterie()
        self._dienst: Batteriedienst | None = None

    def takt(self) -> None:
        """Meldet sich erst an, wenn ein Pack geantwortet hat. Vorher gäbe es nur Vermutungen zu melden."""
        empfangene = self._postfach.abholen()
        if not empfangene:
            return
        werte = dbus_werte(self._batterie.aktualisieren(monotonic(), empfangene, self._multiplus.lesen()))
        if self._dienst is None:
            self._dienst = Batteriedienst(self._bus, werte)
        self._dienst.melden(werte)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    threading.excepthook = lambda fehler: _prozess_beenden(fehler.exc_value)
    DBusGMainLoop(set_as_default=True)
    _abfragen_und_melden(sys.argv[1:])


def _abfragen_und_melden(anschluesse: list[Geraetepfad]) -> None:
    postfach = Postfach()
    for pfad in anschluesse:
        abfrage_starten(pfad, postfach)
    GLib.timeout_add(TAKT_MILLISEKUNDEN, _oder_beenden(Treiber(postfach).takt))
    GLib.MainLoop().run()


def _oder_beenden(aufgabe: Callable[[], None]) -> Callable[[], bool]:
    """GLib verschluckt Ausnahmen und meldet dann für immer die letzten Werte. Lieber neu starten."""

    def ausfuehren() -> bool:
        try:
            aufgabe()
        except Exception as fehler:
            _prozess_beenden(fehler)
        return True

    return ausfuehren


def _prozess_beenden(fehler: BaseException | None) -> None:
    traceback.print_exception(fehler)
    os._exit(1)


if __name__ == "__main__":
    main()
