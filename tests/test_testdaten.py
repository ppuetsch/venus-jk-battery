"""Wächter über die eingecheckten Testdaten: nichts Privates, und zu jedem Fall ein Referenzwert."""

import json

import pytest
from aufzeichnung_anonymisieren import PRIVATE_FELDER, packname
from testfaelle import AUFGEZEICHNET, REFERENZ, SYNTHETISCH, telegramme_laden

from venus_jk_battery.telegramm import felder_lesen

AUFGEZEICHNETE = telegramme_laden(AUFGEZEICHNET)
SYNTHETISCHE = telegramme_laden(SYNTHETISCH)
GUELTIGE = AUFGEZEICHNETE | {
    fall: telegramm for fall, telegramm in SYNTHETISCHE.items() if not fall.startswith("defekt/")
}
REFERENZWERTE = {
    zeile["fall"]: zeile["werte"] for zeile in map(json.loads, REFERENZ.read_text(encoding="utf-8").splitlines())
}


@pytest.mark.parametrize("fall", GUELTIGE)
def test_private_felder_sind_ersetzt(fall: str) -> None:
    felder = felder_lesen(GUELTIGE[fall])

    assert {kennung: felder[kennung] for kennung in PRIVATE_FELDER} == PRIVATE_FELDER


def test_alle_drei_packs_sind_aufgezeichnet() -> None:
    assert {packname(telegramm) for telegramm in AUFGEZEICHNETE.values()} == {"alt_lf304", "neu_lf304", "neu_mb31"}


def test_referenz_enthaelt_genau_die_testfaelle() -> None:
    assert list(REFERENZWERTE) == [*AUFGEZEICHNETE, *SYNTHETISCHE]


def test_referenz_verwirft_genau_die_defekten_telegramme() -> None:
    verworfen = {fall for fall, werte in REFERENZWERTE.items() if werte is None}

    assert verworfen == set(SYNTHETISCHE) - set(GUELTIGE)
