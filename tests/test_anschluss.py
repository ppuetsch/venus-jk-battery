from typing import cast

import pytest
import serial
from bausteine import ALT_LF304
from testfaelle import AUFGEZEICHNET, SYNTHETISCH, telegramme_laden

from venus_jk_battery.anschluss import Postfach, einmal_abfragen
from venus_jk_battery.leseanfrage import alles_lesen
from venus_jk_battery.messung import messung_lesen

GUTES = telegramme_laden(AUFGEZEICHNET)["alt_lf304/entladen/01"]
DEFEKTE = {fall: daten for fall, daten in telegramme_laden(SYNTHETISCH).items() if fall.startswith("defekt/")}


class Portattrappe:
    """Antwortet auf jede Anfrage mit demselben Telegramm."""

    port = "attrappe"

    def __init__(self, antwort: bytes) -> None:
        self._antwort = antwort
        self._eingang = b"Reste der letzten Antwort"
        self.gesendet: list[bytes] = []

    @property
    def in_waiting(self) -> int:
        return len(self._eingang)

    def write(self, daten: bytes) -> None:
        self.gesendet.append(daten)
        self._eingang += self._antwort

    def read(self, anzahl: int) -> bytes:
        gelesen, self._eingang = self._eingang[:anzahl], self._eingang[anzahl:]
        return gelesen


def abgefragt(antwort: bytes) -> tuple[Postfach, Portattrappe]:
    postfach, port = Postfach(), Portattrappe(antwort)
    einmal_abfragen(cast(serial.Serial, port), postfach)
    return postfach, port


def test_gute_antwort_landet_beim_richtigen_pack() -> None:
    postfach, port = abgefragt(GUTES)

    assert port.gesendet == [alles_lesen()]
    assert {pack: empfang.messung for pack, empfang in postfach.abholen().items()} == {ALT_LF304: messung_lesen(GUTES)}


@pytest.mark.parametrize("fall", DEFEKTE)
def test_gestoerte_antwort_wird_verworfen(fall: str) -> None:
    postfach, _ = abgefragt(DEFEKTE[fall])

    assert postfach.abholen() == {}
