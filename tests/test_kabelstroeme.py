"""Fährt die Anlage in jeder Kombination ausgefallener Packs an ihre Grenze und prüft die Kabel."""

from collections.abc import Iterator
from dataclasses import replace
from itertools import chain, combinations

import pytest
from bausteine import ALT_LF304, NEU_LF304, NEU_MB31, PACKS, RUHIG, Anlage
from leitungsnetz import DICKE_ZULEITUNG, DUENNE_ZULEITUNG, PACKVERBINDER, kabelstroeme

from venus_jk_battery.packs import Pack

type Packauswahl = tuple[Pack, ...]

LADEN, ENTLADEN = 1, -1
BIS_ALLE_FRISTEN_ABGELAUFEN_SIND = 320
"""Antwortet kein Pack, gilt fünf Minuten lang die letzte Entladegrenze. So schnell werden die Kabel nicht heiß."""
HOECHSTSTROM_JE_PACK = 135


def auswahlen() -> Iterator[Packauswahl]:
    return chain.from_iterable(combinations(PACKS, anzahl) for anzahl in range(len(PACKS) + 1))


AUSFAELLE = [(stumm, aus) for stumm in auswahlen() for aus in auswahlen() if len(aus) < len(PACKS)]


def bezeichnung(packs: object) -> str:
    return "+".join(pack.kennung for pack in packs) or "keins" if isinstance(packs, tuple) else str(packs)


def anlage_mit_ausfall(stumm: Packauswahl, abgeschaltet: Packauswahl) -> Anlage:
    anlage = Anlage()
    anlage.laufen(10)
    anlage.stumm, anlage.getrennt = set(stumm), set(abgeschaltet)
    for pack in abgeschaltet:
        anlage.messungen[pack] = replace(RUHIG, laden_frei=False, entladen_frei=False)
    return anlage


@pytest.mark.parametrize("richtung", [LADEN, ENTLADEN], ids=["laden", "entladen"])
@pytest.mark.parametrize(("stumm", "abgeschaltet"), AUSFAELLE, ids=bezeichnung)
def test_kein_kabel_und_kein_pack_wird_ueberlastet(
    stumm: Packauswahl, abgeschaltet: Packauswahl, richtung: int
) -> None:
    anlage = anlage_mit_ausfall(stumm, abgeschaltet)
    anlage.strom(richtung * 60)

    stand = anlage.laufen(BIS_ALLE_FRISTEN_ABGELAUFEN_SIND)
    anlage.strom(richtung * (stand.ladegrenze if richtung == LADEN else stand.entladegrenze))

    packstroeme = {pack: messung.strom for pack, messung in anlage.messungen.items()}
    assert all(abs(strom) <= HOECHSTSTROM_JE_PACK for strom in packstroeme.values())
    for kabel, strom in kabelstroeme(packstroeme):
        assert abs(strom) <= kabel.hoechststrom, kabel


def test_leitungsnetz_stimmt_mit_der_dokumentation_ueberein() -> None:
    ohne_pack_1 = kabelstroeme({ALT_LF304: 0, NEU_MB31: 135, NEU_LF304: 135})

    hoechste = {
        gesucht: max(strom for kabel, strom in ohne_pack_1 if kabel is gesucht)
        for gesucht in (DICKE_ZULEITUNG, DUENNE_ZULEITUNG, PACKVERBINDER)
    }

    assert hoechste == pytest.approx({DICKE_ZULEITUNG: 192, DUENNE_ZULEITUNG: 125, PACKVERBINDER: 145}, abs=0.5)
