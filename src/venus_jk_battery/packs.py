"""Die drei Packs der Anlage und woran der Treiber sie erkennt."""

from dataclasses import dataclass

from venus_jk_battery.entladekennfeld import entladestrom_lf304, entladestrom_mb31
from venus_jk_battery.kennfeld import Kennfeld
from venus_jk_battery.ladekennfeld import ladestrom_lf304, ladestrom_mb31
from venus_jk_battery.messung import Messung

type Packname = str


@dataclass(frozen=True)
class Pack:
    name: Packname
    kennung: str
    """Teil der D-Bus-Pfade, deshalb ohne Leerzeichen."""
    baujahr: str
    gemeldete_kapazitaeten: frozenset[int]
    kapazitaet_ah: float
    ladekennfeld: Kennfeld
    entladekennfeld: Kennfeld
    haengt_direkt_an_der_sammelschiene: bool

    def gehoert_zu(self, messung: Messung) -> bool:
        return messung.herstelldatum.startswith(self.baujahr) and messung.kapazitaet in self.gemeldete_kapazitaeten


ALT_LF304 = Pack("Alt LF304", "AltLf304", "22", frozenset({304}), 304, ladestrom_lf304, entladestrom_lf304, True)
NEU_MB31 = Pack("Neu MB31", "NeuMb31", "24", frozenset({310, 314}), 314, ladestrom_mb31, entladestrom_mb31, True)
NEU_LF304 = Pack("Neu LF304", "NeuLf304", "24", frozenset({304}), 304, ladestrom_lf304, entladestrom_lf304, False)
PACKS = (ALT_LF304, NEU_MB31, NEU_LF304)
"""Das BMS von Neu MB31 steht auf 310 Ah. 314 Ah laut Datenblatt gilt auch, falls das jemand berichtigt."""


class PackUnbekanntError(ValueError):
    """Baujahr und Kapazität passen zu keinem der Packs."""


def pack_erkennen(messung: Messung) -> Pack:
    """Am Inhalt, nicht am Port: Die USB-Adapter haben keine Seriennummer und lassen sich vertauschen."""
    for pack in PACKS:
        if pack.gehoert_zu(messung):
            return pack
    raise PackUnbekanntError(f"Herstelldatum {messung.herstelldatum}, Kapazität {messung.kapazitaet} Ah")
