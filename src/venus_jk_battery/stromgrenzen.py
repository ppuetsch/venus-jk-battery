"""Wie viel Strom die ganze Batterie laden und entladen darf. Begründung aller Zahlen: docs/fachlogik.md."""

from dataclasses import dataclass
from enum import Enum

from venus_jk_battery.glaettung import Sekunden
from venus_jk_battery.kennfeld import interpoliert, zulaessiger_strom
from venus_jk_battery.lage import Lage
from venus_jk_battery.messung import Ampere, Messung
from venus_jk_battery.packs import PACKS, Pack
from venus_jk_battery.stromanteile import Packzahl, Stromanteile, Traeger

type Kennlinie = dict[float, float]
"""Messwert und der Anteil des Dauerstroms, der dabei noch erlaubt ist."""

DAUERSTROM_JE_PACK: Ampere = 135
"""Die BMS schalten bei 150 A selbst ab, beim Laden nach 30 s, beim Entladen nach 300 s."""

DAUERSTROM_BEI_AUSFALL_AN_DER_SAMMELSCHIENE: Ampere = 100
"""Schaltet ein Pack mit eigenem Anschluss an die Sammelschiene ab, fließt der ganze Strom des mittleren Packs über
einen einzigen Packverbinder. Dessen Kabel schützt kein Sicherungsautomat. Mit 100 A bleibt es unter 60 °C."""

GESAMTSTROM_MAX: Ampere = 300

RESERVE_ZUM_DATENBLATT = 0.8

ANTEIL_BEI_STUMMEM_PACK = 0.5
LADESTOPP_BEI_STUMMEM_PACK_NACH: Sekunden = 3600
ENTLADESTOPP_OHNE_ANTWORT_NACH: Sekunden = 300

LADEN_JE_HOECHSTER_ZELLE: Kennlinie = {3.45: 1, 3.50: 0.05, 3.55: 0}
ENTLADEN_JE_NIEDRIGSTER_ZELLE: Kennlinie = {3.00: 0, 3.05: 0.003, 3.11: 0.02, 3.12: 0.06, 3.13: 1}
ENTLADEN_BEI_HITZE: Kennlinie = {40: 1, 50: 0}
"""Strenger als das Datenblatt. Für die Kälte gilt dagegen allein das Entladekennfeld."""

STUMME_PACKS: Traeger = "stumme Packs"


class Richtung(Enum):
    LADEN = 1
    ENTLADEN = -1

    def ist_frei(self, messung: Messung) -> bool:
        return messung.laden_frei if self is Richtung.LADEN else messung.entladen_frei


@dataclass(frozen=True)
class Stromgrenzen:
    laden: Ampere
    entladen: Ampere


class Grenzwertrechnung:
    def __init__(self) -> None:
        self._anteile = {richtung: Stromanteile() for richtung in Richtung}
        self._letzte_antwort: Sekunden | None = None
        self._letzte_entladegrenze: Ampere = 0

    def berechnen(self, lage: Lage) -> Stromgrenzen:
        for richtung, anteile in self._anteile.items():
            anteile.aufnehmen(lage.jetzt, _packzahlen(lage, richtung), _stroeme(lage, richtung))
        return Stromgrenzen(laden=self._ladegrenze(lage), entladen=self._entladegrenze(lage))

    def _ladegrenze(self, lage: Lage) -> Ampere:
        if lage.keines_antwortet() or _ist_zu_lange_stumm(lage):
            return 0
        faktor = ANTEIL_BEI_STUMMEM_PACK if lage.stumme else 1
        return faktor * self._gesamtgrenze(lage, Richtung.LADEN)

    def _entladegrenze(self, lage: Lage) -> Ampere:
        """Antwortet kein Pack, gilt die letzte Grenze noch für eine Frist, damit ein kurzer Ausfall nicht gleich
        das Haus vom Speicher trennt."""
        if not lage.keines_antwortet():
            self._letzte_antwort = lage.jetzt
            self._letzte_entladegrenze = self._gesamtgrenze(lage, Richtung.ENTLADEN)
        return 0 if self._frist_ist_abgelaufen(lage.jetzt) else self._letzte_entladegrenze

    def _frist_ist_abgelaufen(self, jetzt: Sekunden) -> bool:
        return self._letzte_antwort is None or jetzt - self._letzte_antwort >= ENTLADESTOPP_OHNE_ANTWORT_NACH

    def _gesamtgrenze(self, lage: Lage, richtung: Richtung) -> Ampere:
        """Der Gesamtstrom, bei dem das erste Pack seine eigene Grenze erreicht."""
        anteile = self._anteile[richtung]
        grenzen = _packgrenzen(lage, richtung)
        if not grenzen:
            return 0
        return min(GESAMTSTROM_MAX, *(grenze / anteile.anteil(traeger) for traeger, grenze in grenzen.items()))


def ladegrenzen_je_pack(lage: Lage) -> dict[Pack, Ampere]:
    """Was jedes sichtbare Pack für sich laden darf. Sperrt sein BMS das Laden, sind es 0 A."""
    return dict.fromkeys(lage.sichtbare, 0.0) | _grenzen_der_beteiligten(lage, Richtung.LADEN)


def _ist_zu_lange_stumm(lage: Lage) -> bool:
    return any(lage.jetzt - seit >= LADESTOPP_BEI_STUMMEM_PACK_NACH for seit in lage.stumme.values())


def _beteiligte(lage: Lage, richtung: Richtung) -> dict[Pack, Messung]:
    return {pack: messung for pack, messung in lage.sichtbare.items() if richtung.ist_frei(messung)}


def _packzahlen(lage: Lage, richtung: Richtung) -> dict[Traeger, Packzahl]:
    zahlen = {pack.name: 1 for pack in _beteiligte(lage, richtung)}
    return zahlen | ({STUMME_PACKS: len(lage.stumme)} if lage.stumme else {})


def _stroeme(lage: Lage, richtung: Richtung) -> dict[Traeger, Ampere]:
    stroeme = {pack.name: messung.strom for pack, messung in _beteiligte(lage, richtung).items()}
    if lage.stumme and lage.verborgener_strom is not None:
        stroeme[STUMME_PACKS] = lage.verborgener_strom
    return {traeger: max(0.0, richtung.value * strom) for traeger, strom in stroeme.items()}


def _packgrenzen(lage: Lage, richtung: Richtung) -> dict[Traeger, Ampere]:
    """Die stummen Packs bekommen zusammen nur die Grenze eines einzigen, denn womöglich führt nur noch eines Strom."""
    grenzen = {pack.name: grenze for pack, grenze in _grenzen_der_beteiligten(lage, richtung).items()}
    if lage.stumme:
        grenzen[STUMME_PACKS] = min(_dauerstrom(lage, richtung), _geschaetzte_zellgrenze(lage, richtung))
    return grenzen


def _grenzen_der_beteiligten(lage: Lage, richtung: Richtung) -> dict[Pack, Ampere]:
    dauerstrom = _dauerstrom(lage, richtung)
    return {
        pack: min(dauerstrom, _zellgrenze(pack, messung, richtung))
        for pack, messung in _beteiligte(lage, richtung).items()
    }


def _dauerstrom(lage: Lage, richtung: Richtung) -> Ampere:
    beteiligte = _beteiligte(lage, richtung).keys() | lage.stumme.keys()
    unbeteiligte = frozenset(PACKS) - beteiligte
    ausfall_an_der_sammelschiene = any(pack.haengt_direkt_an_der_sammelschiene for pack in unbeteiligte)
    if ausfall_an_der_sammelschiene or _koennte_unbemerkt_abgeschaltet_sein(lage):
        return DAUERSTROM_BEI_AUSFALL_AN_DER_SAMMELSCHIENE
    return DAUERSTROM_JE_PACK


def _koennte_unbemerkt_abgeschaltet_sein(lage: Lage) -> bool:
    """Von mehreren stummen Packs ist nur der gemeinsame Strom bekannt. Führt eines keinen, fällt das nicht auf."""
    return len(lage.stumme) > 1


def _zellgrenze(pack: Pack, messung: Messung, richtung: Richtung) -> Ampere:
    if richtung is Richtung.LADEN:
        nach_datenblatt = RESERVE_ZUM_DATENBLATT * zulaessiger_strom(pack.ladekennfeld, messung)
        return min(DAUERSTROM_JE_PACK, nach_datenblatt) * _faktor(LADEN_JE_HOECHSTER_ZELLE, messung.hoechste_zelle)
    nach_datenblatt = RESERVE_ZUM_DATENBLATT * zulaessiger_strom(pack.entladekennfeld, messung)
    bei_hitze = min(_faktor(ENTLADEN_BEI_HITZE, temperatur) for temperatur in messung.zelltemperaturen)
    nach_zellspannung = _faktor(ENTLADEN_JE_NIEDRIGSTER_ZELLE, messung.niedrigste_zelle)
    return min(DAUERSTROM_JE_PACK, nach_datenblatt) * min(bei_hitze, nach_zellspannung)


def _geschaetzte_zellgrenze(lage: Lage, richtung: Richtung) -> Ampere:
    """Die Packs stehen zusammen und hängen parallel. Es gilt das ungünstigste sichtbare Pack als Ersatz."""
    return min(
        _zellgrenze(stummes, messung, richtung) for stummes in lage.stumme for messung in lage.sichtbare.values()
    )


def _faktor(kennlinie: Kennlinie, stelle: float) -> float:
    return interpoliert(tuple(kennlinie), tuple(kennlinie.values()), stelle)
