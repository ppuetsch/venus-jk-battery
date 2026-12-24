from dataclasses import replace

import pytest
from bausteine import RUHIG
from vergleich import (
    VERGLEICHBARE_WERTE,
    Altmeldung,
    abweichungen_beim_dekodieren,
    folgt_auf_pause,
    pausen,
)

from venus_jk_battery.lage import Empfang
from venus_jk_battery.messung import Messung

GEMELDET: dict[str, float | str | None] = {pfad: lesen(RUHIG) for pfad, lesen in VERGLEICHBARE_WERTE.items()}


def abweichende_pfade(messung: Messung, meldezeit: float = 101) -> list[str]:
    meldung = Altmeldung(meldezeit, "com.victronenergy.battery.ttyUSB1", GEMELDET)
    _, abweichungen = abweichungen_beim_dekodieren([("ttyUSB1", Empfang(messung, 100))], [meldung])
    return list(abweichungen)


def test_gleiche_werte_weichen_nicht_ab() -> None:
    assert abweichende_pfade(RUHIG) == []


@pytest.mark.parametrize(
    ("messung", "pfad"),
    [
        (replace(RUHIG, strom=0.2), "Dc/0/Current"),
        (replace(RUHIG, zelltemperaturen=(25, 24)), "System/Temperature2"),
        (replace(RUHIG, ladestand=51), "Soc"),
    ],
)
def test_abweichung_faellt_auf(messung: Messung, pfad: str) -> None:
    assert abweichende_pfade(messung) == [pfad]


def test_veraltetes_telegramm_wird_nicht_verglichen() -> None:
    assert abweichende_pfade(replace(RUHIG, strom=0.2), meldezeit=110) == []


def test_pause_ohne_jede_antwort_faellt_auf() -> None:
    empfangene = [Empfang(RUHIG, zeitpunkt) for zeitpunkt in (100, 101, 112, 113)]
    assert pausen(empfangene) == [(101, 112)]


@pytest.mark.parametrize(("zeitpunkt", "betroffen"), [(101, False), (112, True), (232, True), (233, False)])
def test_takte_nach_einer_pause_zaehlen_nicht(zeitpunkt: float, betroffen: bool) -> None:
    assert folgt_auf_pause(zeitpunkt, [(101, 112)]) is betroffen
