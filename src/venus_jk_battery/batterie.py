"""Fasst die Packs zu der einen Batterie zusammen, die Venus sieht."""

from dataclasses import dataclass

from venus_jk_battery.glaettung import Anstiegsbremse, Sekunden
from venus_jk_battery.ladestand import Ladestandsschaetzung
from venus_jk_battery.lage import Empfangene, Lage, Lagebeurteilung, Victronwerte
from venus_jk_battery.messung import ALARM, WARNUNG, Alarme, Ampere, Prozent, Volt
from venus_jk_battery.spannung import gemeldete_spannung, ladespannung
from venus_jk_battery.stromgrenzen import Grenzwertrechnung

STROMANSTIEG_JE_SEKUNDE: Ampere = 3
SPANNUNGSANSTIEG_JE_SEKUNDE: Volt = 0.01


@dataclass(frozen=True)
class Batteriestand:
    lage: Lage
    spannung: Volt | None
    strom: Ampere | None
    ladestand: Prozent | None
    kapazitaet_ah: float
    ladespannung: Volt
    ladegrenze: Ampere
    entladegrenze: Ampere
    alarme: Alarme


class Batterie:
    def __init__(self) -> None:
        self._lagebeurteilung = Lagebeurteilung()
        self._ladestandsschaetzung = Ladestandsschaetzung()
        self._grenzwertrechnung = Grenzwertrechnung()
        self._ladebremse = Anstiegsbremse(STROMANSTIEG_JE_SEKUNDE)
        self._entladebremse = Anstiegsbremse(STROMANSTIEG_JE_SEKUNDE)
        self._spannungsbremse = Anstiegsbremse(SPANNUNGSANSTIEG_JE_SEKUNDE)

    def aktualisieren(self, jetzt: Sekunden, empfangene: Empfangene, victron: Victronwerte) -> Batteriestand:
        lage = self._lagebeurteilung.beurteilen(jetzt, empfangene, victron)
        grenzen = self._grenzwertrechnung.berechnen(lage)
        return Batteriestand(
            lage=lage,
            spannung=gemeldete_spannung(lage),
            strom=_gesamtstrom(lage),
            ladestand=self._ladestandsschaetzung.berechnen(lage),
            kapazitaet_ah=sum(pack.kapazitaet_ah for pack in (*lage.sichtbare, *lage.stumme)),
            ladespannung=self._spannungsbremse.begrenzen(jetzt, ladespannung(lage)),
            ladegrenze=self._ladebremse.begrenzen(jetzt, grenzen.laden),
            entladegrenze=self._entladebremse.begrenzen(jetzt, grenzen.entladen),
            alarme=_alarme(lage),
        )


def _gesamtstrom(lage: Lage) -> Ampere | None:
    """Die BMS messen genauer, sehen aber den Strom stummer Packs nicht."""
    if lage.stumme and lage.victron.strom is not None:
        return lage.victron.strom
    return lage.sichtbarer_strom if lage.sichtbare else None


def _alarme(lage: Lage) -> Alarme:
    alarme: Alarme = {}
    for messung in lage.sichtbare.values():
        for name, stufe in messung.alarme.items():
            alarme[name] = max(stufe, alarme.get(name, 0))
    if not lage.alle_antworten():
        alarme["BmsCable"] = ALARM if lage.keines_antwortet() else WARNUNG
    return alarme
