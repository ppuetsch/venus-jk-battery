"""Ordnet jedes Pack ein: sichtbar, stumm oder getrennt."""

from collections.abc import Mapping
from dataclasses import dataclass

from venus_jk_battery.glaettung import Glaettung, Sekunden
from venus_jk_battery.messung import Ampere, Messung, Volt
from venus_jk_battery.packs import PACKS, Pack

STUMM_NACH: Sekunden = 5
"""Fünf verpasste Abfragen. Länger darf eine alte Packspannung die Ladespannung nicht mitbestimmen."""

BEOBACHTUNGSZEIT: Sekunden = 60
ZEITKONSTANTE: Sekunden = 20
"""Victron und die BMS messen nicht gleichzeitig. Bei schnellen Wechseln weichen sie bis 19 A ab, geglättet bis
2,1 A."""

VERBORGENER_STROM_AB: Ampere = 3
GESAMTSTROM_FUER_URTEIL_AB: Ampere = 25
"""Ein Pack trägt mindestens 30 %, hier 7,5 A. Auch bei doppelt so großer Abweichung wie gemessen (4,2 A)
bleiben davon 3,3 A, also mehr als VERBORGENER_STROM_AB."""


@dataclass(frozen=True)
class Empfang:
    messung: Messung
    zeitpunkt: Sekunden

    def ist_frisch(self, jetzt: Sekunden) -> bool:
        return jetzt - self.zeitpunkt <= STUMM_NACH


@dataclass(frozen=True)
class Victronwerte:
    """Vom MultiPlus gemessen, positiver Strom lädt die Batterie. None heißt nicht verfügbar."""

    spannung: Volt | None
    strom: Ampere | None


type Empfangene = Mapping[Pack, Empfang]


@dataclass(frozen=True)
class Lage:
    jetzt: Sekunden
    sichtbare: dict[Pack, Messung]
    stumme: dict[Pack, Sekunden]
    """Packs ohne Antwort, die noch Strom führen können, und der Zeitpunkt, seit dem das so ist."""
    getrennte: frozenset[Pack]
    """Packs ohne Antwort, die nachweislich keinen Strom führen."""
    victron: Victronwerte

    @property
    def sichtbarer_strom(self) -> Ampere:
        return sum(messung.strom for messung in self.sichtbare.values())

    @property
    def verborgener_strom(self) -> Ampere | None:
        """Was die stummen Packs zusammen führen."""
        return None if self.victron.strom is None else self.victron.strom - self.sichtbarer_strom

    def alle_antworten(self) -> bool:
        return not self.stumme and not self.getrennte

    def keines_antwortet(self) -> bool:
        return not self.sichtbare


class Lagebeurteilung:
    """Solange nichts anderes bewiesen ist, gilt ein stummes Pack als verbunden: Ein defekter Adapter ist
    wahrscheinlicher als ein abgeschaltetes Pack, und die Annahme führt zur kleineren Ladegrenze."""

    def __init__(self) -> None:
        self._stumm_seit: dict[Pack, Sekunden] = {}
        self._getrennte: frozenset[Pack] = frozenset()
        self._stromvergleich = _Stromvergleich()

    def beurteilen(self, jetzt: Sekunden, empfangene: Empfangene, victron: Victronwerte) -> Lage:
        sichtbare = {pack: empfang.messung for pack, empfang in empfangene.items() if empfang.ist_frisch(jetzt)}
        ohne_antwort = frozenset(PACKS) - sichtbare.keys()
        strom = sum(messung.strom for messung in sichtbare.values())
        self._stromvergleich.aufnehmen(jetzt, ohne_antwort, victron.strom, strom)
        self._getrennte = self._getrennte_ermitteln(ohne_antwort)
        self._stumm_seit = {
            pack: self._stumm_seit.get(pack, jetzt) for pack in PACKS if pack in self._stumme(ohne_antwort)
        }
        return Lage(jetzt, sichtbare, dict(self._stumm_seit), self._getrennte, victron)

    def _stumme(self, ohne_antwort: frozenset[Pack]) -> frozenset[Pack]:
        return ohne_antwort - self._getrennte

    def _getrennte_ermitteln(self, ohne_antwort: frozenset[Pack]) -> frozenset[Pack]:
        if self._stromvergleich.beweist_strom():
            return frozenset()
        if self._stromvergleich.beweist_trennung():
            return ohne_antwort
        return self._getrennte & ohne_antwort


class _Stromvergleich:
    """Vergleicht den Strom am MultiPlus mit der Summe der sichtbaren Packs."""

    def __init__(self) -> None:
        self._ohne_antwort: frozenset[Pack] = frozenset()
        self._neu_beginnen()

    def _neu_beginnen(self) -> None:
        self._beginn: Sekunden | None = None
        self._dauer: Sekunden = 0
        self._gesamt = Glaettung(ZEITKONSTANTE)
        self._verborgen = Glaettung(ZEITKONSTANTE)

    def aufnehmen(
        self, jetzt: Sekunden, ohne_antwort: frozenset[Pack], gesamtstrom: Ampere | None, sichtbarer_strom: Ampere
    ) -> None:
        if ohne_antwort != self._ohne_antwort or gesamtstrom is None:
            self._neu_beginnen()
        self._ohne_antwort = ohne_antwort
        if gesamtstrom is None:
            return
        self._beginn = jetzt if self._beginn is None else self._beginn
        self._dauer = jetzt - self._beginn
        self._gesamt.aufnehmen(jetzt, gesamtstrom)
        self._verborgen.aufnehmen(jetzt, gesamtstrom - sichtbarer_strom)

    def beweist_strom(self) -> bool:
        return self._ist_aussagekraeftig() and abs(self._verborgen.wert) >= VERBORGENER_STROM_AB

    def beweist_trennung(self) -> bool:
        genug_strom = abs(self._gesamt.wert) >= GESAMTSTROM_FUER_URTEIL_AB
        return self._ist_aussagekraeftig() and genug_strom and not self.beweist_strom()

    def _ist_aussagekraeftig(self) -> bool:
        return bool(self._ohne_antwort) and self._dauer >= BEOBACHTUNGSZEIT
