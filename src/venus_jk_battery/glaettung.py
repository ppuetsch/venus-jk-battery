"""Zeitliches Verhalten einzelner Zahlenwerte."""

from math import exp

type Sekunden = float


class Glaettung:
    """Gleitender Mittelwert, bei dem ältere Werte mit der Zeitkonstante an Gewicht verlieren."""

    def __init__(self, zeitkonstante: Sekunden) -> None:
        self._zeitkonstante = zeitkonstante
        self._zuletzt: Sekunden | None = None
        self.wert = 0.0

    def aufnehmen(self, jetzt: Sekunden, neuer_wert: float) -> None:
        if self._zuletzt is None:
            self.wert = neuer_wert
        else:
            gewicht_des_alten = exp(-(jetzt - self._zuletzt) / self._zeitkonstante)
            self.wert = gewicht_des_alten * self.wert + (1 - gewicht_des_alten) * neuer_wert
        self._zuletzt = jetzt


class Anstiegsbremse:
    """Grenzen sinken sofort und steigen langsam. Ohne die Bremse schwingt die Regelung: Weniger Strom senkt die
    Zellspannung, das gibt mehr Strom frei, und die Zellspannung steigt wieder."""

    def __init__(self, anstieg_je_sekunde: float) -> None:
        self._anstieg_je_sekunde = anstieg_je_sekunde
        self._zuletzt: tuple[Sekunden, float] | None = None

    def begrenzen(self, jetzt: Sekunden, sollwert: float) -> float:
        if self._zuletzt is not None:
            zeitpunkt, bisher = self._zuletzt
            sollwert = min(sollwert, bisher + self._anstieg_je_sekunde * (jetzt - zeitpunkt))
        self._zuletzt = jetzt, sollwert
        return sollwert
