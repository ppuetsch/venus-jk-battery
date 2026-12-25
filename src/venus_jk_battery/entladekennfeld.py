"""Zulässiger Dauerentladestrom der Zellen nach Datenblatt. Herkunft und Regeln: docs/fachlogik.md."""

from venus_jk_battery.kennfeld import CRate, PRate, strom_lf304, strom_mb31
from venus_jk_battery.messung import Ampere, Grad, Prozent, Volt

LF304_LADESTAND: tuple[Prozent, ...] = (5, 10, 20, 30)
LF304_DAUERENTLADEN: dict[Grad, tuple[CRate, ...]] = {
    -36: (0, 0, 0, 0),
    -35: (0, 0, 0.1, 0.1),
    -30: (0.03, 0.06, 0.12, 0.25),
    -20: (0.06, 0.12, 0.25, 0.5),
    -10: (0.19, 0.38, 0.5, 0.5),
    0: (0.28, 0.56, 1, 1),
    25: (0.38, 0.75, 1, 1),
    60: (0.38, 0.75, 1, 1),
    65: (0, 0, 0, 0),
}
"""EVE PBRI-LF304-D06-01, Version E, Tabelle 12. Ab 30 % ändert sich nichts mehr. Die Spalte 0 % (überall 0) fehlt mit
Absicht: Zeigt ein BMS zu früh 0 %, sperrte es sonst die ganze Batterie. Das Entladeende regelt die Zellspannung."""

MB31_DAUERENTLADEN: dict[Grad, PRate] = {-30: 0, -20: 0.5, 55: 0.5, 60: 0}
"""EVE PBRI-MB31-D06-01, Version A, Tabelle 7, gültig für jeden Ladestand."""


def entladestrom_lf304(temperatur: float, ladestand: Prozent, _zellspannung: Volt) -> Ampere:
    return strom_lf304(LF304_DAUERENTLADEN, LF304_LADESTAND, temperatur, ladestand)


def entladestrom_mb31(temperatur: float, _ladestand: Prozent, zellspannung: Volt) -> Ampere:
    return strom_mb31(MB31_DAUERENTLADEN, temperatur, zellspannung)
