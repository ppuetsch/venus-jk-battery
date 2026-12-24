"""Ladestand der ganzen Batterie, auch wenn einzelne Packs nicht antworten."""

from venus_jk_battery.lage import Lage
from venus_jk_battery.messung import Prozent
from venus_jk_battery.packs import Pack


class Ladestandsschaetzung:
    """Parallele Packs laden und entladen gemeinsam. Ein stummes Pack bekommt deshalb die mittlere Änderung der
    sichtbaren. So springt der gemeldete Ladestand nicht, wenn ein Pack verstummt."""

    def __init__(self) -> None:
        self._ladestaende: dict[Pack, Prozent] = {}

    def berechnen(self, lage: Lage) -> Prozent | None:
        gemessen = {pack: messung.ladestand for pack, messung in lage.sichtbare.items()}
        aenderung = self._mittlere_aenderung(gemessen)
        geschaetzt = {
            pack: min(100, max(0, self._ladestaende[pack] + aenderung))
            for pack in lage.stumme
            if pack in self._ladestaende
        }
        self._ladestaende |= gemessen | geschaetzt
        return _nach_kapazitaet_gewichtet(gemessen | geschaetzt)

    def _mittlere_aenderung(self, gemessen: dict[Pack, Prozent]) -> Prozent:
        aenderungen = [
            ladestand - self._ladestaende[pack] for pack, ladestand in gemessen.items() if pack in self._ladestaende
        ]
        return sum(aenderungen) / len(aenderungen) if aenderungen else 0


def _nach_kapazitaet_gewichtet(ladestaende: dict[Pack, Prozent]) -> Prozent | None:
    if not ladestaende:
        return None
    kapazitaet = sum(pack.kapazitaet_ah for pack in ladestaende)
    return sum(pack.kapazitaet_ah * ladestand for pack, ladestand in ladestaende.items()) / kapazitaet
