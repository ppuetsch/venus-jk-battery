"""Misst, wie sich der Gesamtstrom auf die parallelen Packs verteilt."""

from collections.abc import Mapping

from venus_jk_battery.glaettung import Glaettung, Sekunden
from venus_jk_battery.messung import Ampere

type Traeger = str
"""Ein Pack oder die Gruppe aller stummen Packs."""
type Anteil = float
type Packzahl = int

ZEITKONSTANTE: Sekunden = 30
MESSDAUER_BIS_GUELTIG: Sekunden = 60
GESAMTSTROM_FUER_MESSUNG_AB: Ampere = 20
MESSUNG_VERFAELLT_NACH: Sekunden = 3600
"""Die Aufteilung hängt vom Ladestand ab. Was gestern bei voller Batterie galt, stimmt heute nicht mehr."""

ZUSCHLAG_OHNE_MESSUNG = 1.2
"""Gemessen führte ein Pack bei mittlerem Ladestand bis zu 36 statt 33 %, über 90 % Ladestand bis zu 41 %."""

MINDESTANTEIL_AM_GLEICHANTEIL = 0.5
"""Ein Pack, das gerade wenig Strom führt, kann kurz darauf wieder mehr führen."""


class Stromanteile:
    """Gilt für eine Stromrichtung, denn beim Laden und Entladen verteilt sich der Strom verschieden."""

    def __init__(self) -> None:
        self._packzahlen: dict[Traeger, Packzahl] = {}
        self._messung_verwerfen()

    def _messung_verwerfen(self) -> None:
        self._stroeme = {traeger: Glaettung(ZEITKONSTANTE) for traeger in self._packzahlen}
        self._messdauer: Sekunden = 0
        self._letzte_messung: Sekunden | None = None
        self._misst_ohne_pause = False

    def aufnehmen(
        self, jetzt: Sekunden, packzahlen: Mapping[Traeger, Packzahl], stroeme: Mapping[Traeger, Ampere]
    ) -> None:
        """Ströme in der betrachteten Richtung zählen positiv. Fehlt der Strom eines Trägers, gilt der alte Stand."""
        if packzahlen != self._packzahlen or self._messung_ist_verfallen(jetzt):
            self._packzahlen = dict(packzahlen)
            self._messung_verwerfen()
        if stroeme.keys() == packzahlen.keys() and sum(stroeme.values()) >= GESAMTSTROM_FUER_MESSUNG_AB:
            self._messen(jetzt, stroeme)
        else:
            self._misst_ohne_pause = False

    def _messung_ist_verfallen(self, jetzt: Sekunden) -> bool:
        return self._letzte_messung is not None and jetzt - self._letzte_messung > MESSUNG_VERFAELLT_NACH

    def _messen(self, jetzt: Sekunden, stroeme: Mapping[Traeger, Ampere]) -> None:
        """Geglättet wird über die Messdauer statt über die Uhrzeit. Sonst verdrängt nach einer Pause der erste Wert
        alle früheren, und der ist bei einem Lastsprung schief, weil die Packs nicht gleichzeitig antworten."""
        if self._misst_ohne_pause and self._letzte_messung is not None:
            self._messdauer += jetzt - self._letzte_messung
        self._letzte_messung = jetzt
        self._misst_ohne_pause = True
        for traeger, strom in stroeme.items():
            self._stroeme[traeger].aufnehmen(self._messdauer, strom)

    def anteil(self, traeger: Traeger) -> Anteil:
        gleichanteil = self._packzahlen[traeger] / sum(self._packzahlen.values())
        if self._messdauer < MESSDAUER_BIS_GUELTIG:
            return min(1.0, ZUSCHLAG_OHNE_MESSUNG * gleichanteil)
        gemessen = self._stroeme[traeger].wert / sum(strom.wert for strom in self._stroeme.values())
        return max(gemessen, MINDESTANTEIL_AM_GLEICHANTEIL * gleichanteil)
