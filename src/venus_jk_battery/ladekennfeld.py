"""Zulässiger Dauerladestrom der Zellen nach Datenblatt. Herkunft und Regeln: docs/fachlogik.md."""

from venus_jk_battery.kennfeld import CRate, PRate, strom_lf304, strom_mb31
from venus_jk_battery.messung import Ampere, Grad, Prozent, Volt

LF304_LADESTAND: tuple[Prozent, ...] = (0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98)
LF304_DAUERLADEN: dict[Grad, tuple[CRate, ...]] = {
    -10: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    -5: (0.15, 0.15, 0.15, 0.15, 0.12, 0.12, 0.08, 0.08, 0.07, 0.05, 0.05, 0.05),
    0: (0.3, 0.3, 0.3, 0.25, 0.12, 0.12, 0.1, 0.1, 0.08, 0.08, 0.05, 0.05),
    5: (0.45, 0.45, 0.35, 0.35, 0.25, 0.25, 0.19, 0.16, 0.13, 0.12, 0.12, 0.12),
    10: (0.7, 0.68, 0.65, 0.56, 0.5, 0.5, 0.37, 0.37, 0.37, 0.37, 0.12, 0.12),
    25: (1, 1, 1, 1, 1, 1, 1, 1, 1, 0.8, 0.5, 0.5),
    45: (1, 1, 1, 1, 1, 1, 1, 1, 1, 0.8, 0.5, 0.5),
    55: (0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.4, 0.4),
    60: (0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28),
    65: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
}
"""EVE PBRI-LF304-D06-01, Version E, Tabelle 9. Die Spalte 100 % (überall 0) fehlt mit Absicht: Meldet ein BMS zu
früh 100 %, käme die Anlage sonst nie zur echten Vollladung, die den Ladestand neu abgleicht."""

MB31_KAELTEGRENZE: Grad = 0
MB31_DAUERLADEN: dict[Grad, PRate] = {0: 0.05, 5: 0.12, 10: 0.3, 15: 0.5, 55: 0.5, 60: 0}
"""EVE PBRI-MB31-D06-01, Version A, Tabelle 5, gültig für jeden Ladestand."""


def ladestrom_lf304(temperatur: float, ladestand: Prozent, _zellspannung: Volt) -> Ampere:
    return strom_lf304(LF304_DAUERLADEN, LF304_LADESTAND, temperatur, ladestand)


def ladestrom_mb31(temperatur: float, _ladestand: Prozent, zellspannung: Volt) -> Ampere:
    return 0 if temperatur < MB31_KAELTEGRENZE else strom_mb31(MB31_DAUERLADEN, temperatur, zellspannung)
