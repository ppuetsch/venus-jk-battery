"""Welche Spannung der Treiber meldet und bis zu welcher Spannung geladen wird."""

from venus_jk_battery.lage import Lage
from venus_jk_battery.messung import ZELLENZAHL, Messung, Volt

ZELLSPANNUNG_VOLL: Volt = 3.45
LADESPANNUNG_MAX: Volt = ZELLENZAHL * ZELLSPANNUNG_VOLL
LADESPANNUNG_MIN: Volt = 53.2
"""3,325 V je Zelle, die bisherige Erhaltungsspannung. Darunter nimmt eine volle Zelle nichts mehr auf."""

ENTLADESCHLUSSSPANNUNG: Volt = 49.6

ABWEICHUNG_ZU_VICTRON_MAX: Volt = 0.6
"""Gemessen wurden bis 135 A höchstens 0,41 V zwischen MultiPlus und Pack."""


def gemeldete_spannung(lage: Lage) -> Volt | None:
    """Venus gleicht mit diesem Wert den Leitungsverlust aus und hebt die Ladespannung an, solange er zu niedrig
    ist. Im Zweifel gilt deshalb der höhere Wert."""
    packspannungen = [messung.spannung for messung in lage.sichtbare.values()]
    if packspannungen and lage.alle_antworten() and _passt_zu_victron(max(packspannungen), lage.victron.spannung):
        return max(packspannungen)
    victronspannung = [] if lage.victron.spannung is None else [lage.victron.spannung]
    return max(packspannungen + victronspannung, default=None)


def _passt_zu_victron(packspannung: Volt, victronspannung: Volt | None) -> bool:
    return victronspannung is None or abs(victronspannung - packspannung) <= ABWEICHUNG_ZU_VICTRON_MAX


def ladespannung(lage: Lage) -> Volt:
    ladende = [messung for messung in lage.sichtbare.values() if messung.laden_frei]
    return min((_ladespannung_fuer(messung) for messung in ladende), default=LADESPANNUNG_MAX)


def _ladespannung_fuer(messung: Messung) -> Volt:
    """Die Packspannung, bei der die höchste Zelle voll ist, wenn ihr Vorsprung vor dem Mittel so bleibt."""
    vorsprung = messung.hoechste_zelle - messung.mittlere_zelle
    return max(LADESPANNUNG_MIN, LADESPANNUNG_MAX - ZELLENZAHL * vorsprung)
