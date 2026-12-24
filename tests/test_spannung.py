from dataclasses import replace

import pytest
from bausteine import ALT_LF304, NEU_LF304, NEU_MB31, PACKS, RUHIG, drei_packs, lage, mit_zelle
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.lage import Victronwerte
from venus_jk_battery.spannung import gemeldete_spannung, ladespannung

SPANNUNGEN = st.floats(48, 56)


def victron(spannung: float | None) -> Victronwerte:
    return Victronwerte(spannung=spannung, strom=None)


def test_bei_drei_antworten_gilt_das_hoechste_pack() -> None:
    packs = drei_packs() | {NEU_LF304: replace(RUHIG, spannung=53.3)}

    assert gemeldete_spannung(lage(packs, victron=victron(53.6))) == 53.3


def test_fehlt_ein_pack_gilt_victron() -> None:
    packs = {ALT_LF304: RUHIG, NEU_LF304: RUHIG}

    assert gemeldete_spannung(lage(packs, stumme={NEU_MB31: 0}, victron=victron(53.5))) == 53.5
    assert gemeldete_spannung(lage(packs, getrennte=[NEU_MB31], victron=victron(53.5))) == 53.5


def test_beim_entladen_liegt_victron_tiefer_und_das_pack_gilt() -> None:
    packs = {ALT_LF304: RUHIG, NEU_LF304: RUHIG}

    assert gemeldete_spannung(lage(packs, stumme={NEU_MB31: 0}, victron=victron(52.8))) == 53.12


@pytest.mark.parametrize(("victronspannung", "gemeldet"), [(53.7, 53.12), (53.8, 53.8), (52.0, 53.12)])
def test_bei_unplausibler_differenz_gilt_der_hoehere_wert(victronspannung: float, gemeldet: float) -> None:
    assert gemeldete_spannung(lage(drei_packs(), victron=victron(victronspannung))) == gemeldet


def test_ohne_packs_gilt_victron_und_ohne_beide_nichts() -> None:
    stumme = dict.fromkeys(PACKS, 0.0)

    assert gemeldete_spannung(lage({}, stumme=stumme, victron=victron(53.5))) == 53.5
    assert gemeldete_spannung(lage({}, stumme=stumme)) is None


@given(st.lists(SPANNUNGEN, min_size=3, max_size=3), st.none() | SPANNUNGEN, st.integers(1, 3))
def test_nie_weniger_als_das_hoechste_sichtbare_pack(
    spannungen: list[float], victronspannung: float | None, anzahl: int
) -> None:
    alle = {pack: replace(RUHIG, spannung=wert) for pack, wert in zip(PACKS, spannungen, strict=True)}
    sichtbare = dict(list(alle.items())[:anzahl])
    stumme = {pack: 0.0 for pack in PACKS if pack not in sichtbare}

    gemeldet = gemeldete_spannung(lage(sichtbare, stumme=stumme, victron=victron(victronspannung)))

    assert gemeldet is not None
    assert gemeldet >= max(messung.spannung for messung in sichtbare.values())


def test_gleiche_zellen_laden_bis_zur_vollen_spannung() -> None:
    assert ladespannung(lage(drei_packs())) == pytest.approx(55.2)


@given(st.floats(3.33, 3.40))
def test_die_hoechste_zelle_endet_bei_3_45_volt(hoechste: float) -> None:
    messung = mit_zelle(hoechste)

    spannung = ladespannung(lage(drei_packs() | {NEU_MB31: messung}))

    assert spannung / 16 + (messung.hoechste_zelle - messung.mittlere_zelle) == pytest.approx(3.45)


def test_starker_ausreisser_senkt_hoechstens_bis_zur_erhaltungsspannung() -> None:
    assert ladespannung(lage(drei_packs(mit_zelle(3.6)))) == 53.2


def test_ein_gesperrtes_pack_bestimmt_die_ladespannung_nicht() -> None:
    gesperrt = replace(mit_zelle(3.6), laden_frei=False)

    assert ladespannung(lage(drei_packs() | {NEU_MB31: gesperrt})) == pytest.approx(55.2)
