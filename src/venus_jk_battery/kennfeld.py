"""Rechnet mit den Stromtabellen der Zelldatenblätter. Herkunft und Regeln: docs/fachlogik.md."""

from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence

from venus_jk_battery.messung import Ampere, Grad, Messung, Prozent, Volt

type CRate = float
type PRate = float
type Kennfeld = Callable[[float, Prozent, Volt], Ampere]
"""Zelltemperatur, Ladestand und Zellspannung ergeben den Strom, noch ohne Reserve."""

LF304_NENNKAPAZITAET_AH = 304
MB31_LEISTUNG_BEI_1P_WATT = 1004.8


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


def strom_lf304(
    tabelle: Mapping[Grad, Sequence[CRate]], ladestaende: Sequence[Prozent], temperatur: float, ladestand: Prozent
) -> Ampere:
    je_temperatur = [interpoliert(ladestaende, zeile, ladestand) for zeile in tabelle.values()]
    return LF304_NENNKAPAZITAET_AH * interpoliert(tuple(tabelle), je_temperatur, temperatur)


def strom_mb31(tabelle: Mapping[Grad, PRate], temperatur: float, zellspannung: Volt) -> Ampere:
    """Das Datenblatt begrenzt die Leistung. Eine höhere Zellspannung erlaubt deshalb weniger Strom."""
    p_rate = interpoliert(tuple(tabelle), tuple(tabelle.values()), temperatur)
    return p_rate * MB31_LEISTUNG_BEI_1P_WATT / zellspannung


def zulaessiger_strom(kennfeld: Kennfeld, messung: Messung) -> Ampere:
    """Es gilt die ungünstigste Temperatur beider Fühler, denn Kälte und Hitze begrenzen beide."""
    return min(
        kennfeld(temperatur, messung.ladestand, messung.hoechste_zelle)
        for angezeigt in messung.zelltemperaturen
        for temperatur in moegliche_temperaturen(angezeigt)
    )


def moegliche_temperaturen(angezeigt: Grad) -> list[float]:
    """Das BMS schneidet Nachkommastellen ab: 18,7 °C kommt als 18 an, −0,7 °C vermutlich als 0."""
    if angezeigt > 0:
        return [angezeigt, angezeigt + 1]
    if angezeigt < 0:
        return [angezeigt - 1, angezeigt]
    return [-1, 0, 1]
