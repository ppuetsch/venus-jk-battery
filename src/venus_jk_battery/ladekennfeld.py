"""Zulässiger Dauerladestrom der Zellen nach Datenblatt. Herkunft und Regeln: docs/fachlogik.md."""

from bisect import bisect_right
from collections.abc import Callable, Sequence

from venus_jk_battery.messung import Ampere, Grad, Messung, Prozent, Volt

type CRate = float
type PRate = float
type Ladekennfeld = Callable[[float, Prozent, Volt], Ampere]
"""Zelltemperatur, Ladestand und Zellspannung ergeben den Strom, noch ohne Reserve."""

LF304_NENNKAPAZITAET_AH = 304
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

MB31_LEISTUNG_BEI_1P_WATT = 1004.8
MB31_KAELTEGRENZE: Grad = 0
MB31_DAUERLADEN: dict[Grad, PRate] = {0: 0.05, 5: 0.12, 10: 0.3, 15: 0.5, 55: 0.5, 60: 0}
"""EVE PBRI-MB31-D06-01, Version A, Tabelle 5, gültig für jeden Ladestand."""


def interpoliert(stuetzstellen: Sequence[float], werte: Sequence[float], stelle: float) -> float:
    """Linear zwischen den Stützstellen, außerhalb gilt der Randwert."""
    if stelle <= stuetzstellen[0]:
        return werte[0]
    if stelle >= stuetzstellen[-1]:
        return werte[-1]
    rechts = bisect_right(stuetzstellen, stelle)
    links = rechts - 1
    fortschritt = (stelle - stuetzstellen[links]) / (stuetzstellen[rechts] - stuetzstellen[links])
    return werte[links] + fortschritt * (werte[rechts] - werte[links])


def ladestrom_lf304(temperatur: float, ladestand: Prozent, _zellspannung: Volt) -> Ampere:
    je_temperatur = [interpoliert(LF304_LADESTAND, zeile, ladestand) for zeile in LF304_DAUERLADEN.values()]
    return LF304_NENNKAPAZITAET_AH * interpoliert(tuple(LF304_DAUERLADEN), je_temperatur, temperatur)


def ladestrom_mb31(temperatur: float, _ladestand: Prozent, zellspannung: Volt) -> Ampere:
    """Das Datenblatt begrenzt die Leistung. Eine höhere Zellspannung erlaubt deshalb weniger Strom."""
    if temperatur < MB31_KAELTEGRENZE:
        return 0
    p_rate = interpoliert(tuple(MB31_DAUERLADEN), tuple(MB31_DAUERLADEN.values()), temperatur)
    return p_rate * MB31_LEISTUNG_BEI_1P_WATT / zellspannung


def zulaessiger_ladestrom(kennfeld: Ladekennfeld, messung: Messung) -> Ampere:
    """Es gilt die ungünstigste Temperatur beider Fühler, denn Kälte und Hitze begrenzen beide."""
    return min(
        kennfeld(temperatur, messung.ladestand, messung.hoechste_zelle)
        for angezeigt in messung.zelltemperaturen
        for temperatur in moegliche_temperaturen(angezeigt)
    )


def moegliche_temperaturen(angezeigt: Grad) -> tuple[float, ...]:
    """Das BMS schneidet Nachkommastellen ab: 18,7 °C kommt als 18 an, −0,7 °C vermutlich als 0."""
    if angezeigt > 0:
        return angezeigt, angezeigt + 1
    if angezeigt < 0:
        return angezeigt - 1, angezeigt
    return -1, 0, 1
