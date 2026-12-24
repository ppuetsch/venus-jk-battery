"""Packs, Messungen und Zeitabläufe für die Tests der Fachlogik."""

from collections.abc import Iterable
from dataclasses import replace

from venus_jk_battery.batterie import Batterie, Batteriestand
from venus_jk_battery.lage import Empfang, Lage, Victronwerte
from venus_jk_battery.messung import Messung
from venus_jk_battery.packs import ALT_LF304, NEU_LF304, NEU_MB31, PACKS, Pack

OHNE_VICTRON = Victronwerte(spannung=None, strom=None)
RUHIG = Messung(
    zellspannungen=(3.32,) * 16,
    temperatur_mosfet=22,
    zelltemperaturen=(25, 25),
    spannung=53.12,
    strom=0,
    ladestand=50,
    ladezyklen=100,
    kapazitaet=304,
    laden_frei=True,
    entladen_frei=True,
    balanciert=False,
    alarme={},
    herstelldatum="2408",
    version="11.XA S11.48",
)


def mit_zelle(spannung: float, messung: Messung = RUHIG) -> Messung:
    return replace(messung, zellspannungen=(*messung.zellspannungen[1:], spannung))


def mit_strom(strom: float) -> Messung:
    return replace(RUHIG, strom=strom)


def drei_packs(messung: Messung = RUHIG) -> dict[Pack, Messung]:
    return dict.fromkeys(PACKS, messung)


def lage(
    sichtbare: dict[Pack, Messung],
    *,
    jetzt: float = 0,
    stumme: dict[Pack, float] | None = None,
    getrennte: Iterable[Pack] = (),
    victron: Victronwerte = OHNE_VICTRON,
) -> Lage:
    return Lage(jetzt, sichtbare, stumme or {}, frozenset(getrennte), victron)


class Anlage:
    """Spielt die Zeit im Sekundentakt ab. Stumme Packs führen weiter Strom, getrennte nicht."""

    def __init__(self) -> None:
        self.jetzt = 1000.0
        self.messungen = drei_packs()
        self.stumm: set[Pack] = set()
        self.getrennt: set[Pack] = set()
        self.victron_erreichbar = True
        self.abweichung_am_victron = 0.0
        self._empfangene: dict[Pack, Empfang] = {}
        self._batterie = Batterie()

    def strom(self, gesamt: float) -> None:
        verbundene = [pack for pack in PACKS if pack not in self.getrennt]
        for pack in PACKS:
            anteil = gesamt / len(verbundene) if pack in verbundene else 0
            self.messungen[pack] = replace(self.messungen[pack], strom=anteil)

    def laufen(self, sekunden: int) -> Batteriestand:
        stand = self._takt()
        for _ in range(sekunden - 1):
            stand = self._takt()
        return stand

    def _takt(self) -> Batteriestand:
        self.jetzt += 1
        for pack in set(PACKS) - self.stumm:
            self._empfangene[pack] = Empfang(self.messungen[pack], self.jetzt)
        return self._batterie.aktualisieren(self.jetzt, self._empfangene, self._victron())

    def _victron(self) -> Victronwerte:
        if not self.victron_erreichbar:
            return OHNE_VICTRON
        strom = sum(messung.strom for messung in self.messungen.values())
        return Victronwerte(spannung=53.2, strom=strom + self.abweichung_am_victron)


__all__ = ["ALT_LF304", "NEU_LF304", "NEU_MB31", "PACKS"]
