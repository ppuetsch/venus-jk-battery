import pytest
from hypothesis import given
from hypothesis import strategies as st
from telegramm_bauen import mit_ersetzten_feldern
from testfaelle import AUFGEZEICHNET, SYNTHETISCH, telegramme_laden

from venus_jk_battery.telegramm import ZELLSPANNUNGEN, TelegrammUngueltigError, felder_lesen

AUFGEZEICHNETE = telegramme_laden(AUFGEZEICHNET)
SYNTHETISCHE = telegramme_laden(SYNTHETISCH)
BEISPIEL = next(iter(AUFGEZEICHNETE.values()))
LADESTAND = 0x85
UNBEKANNTE_KENNUNG = 0x01


@pytest.mark.parametrize("fall", AUFGEZEICHNETE)
def test_aufgezeichnetes_telegramm_hat_16_zellen_und_bleibt_beim_neubau_gleich(fall: str) -> None:
    telegramm = AUFGEZEICHNETE[fall]

    assert felder_lesen(telegramm)[ZELLSPANNUNGEN][0] == 16 * 3
    assert mit_ersetzten_feldern(telegramm, {}) == telegramm


@pytest.mark.parametrize("fall", [fall for fall in SYNTHETISCHE if fall.startswith("defekt/")])
def test_defektes_telegramm_wird_abgelehnt(fall: str) -> None:
    with pytest.raises(TelegrammUngueltigError):
        felder_lesen(SYNTHETISCHE[fall])


@given(position=st.integers(0, len(BEISPIEL) - 1), bit=st.integers(0, 7))
def test_jedes_einzelne_gekippte_bit_wird_erkannt(position: int, bit: int) -> None:
    gestoert = bytearray(BEISPIEL)
    gestoert[position] ^= 1 << bit

    with pytest.raises(TelegrammUngueltigError):
        felder_lesen(bytes(gestoert))


@given(laenge=st.integers(0, len(BEISPIEL) - 1))
def test_jedes_abgeschnittene_telegramm_wird_erkannt(laenge: int) -> None:
    with pytest.raises(TelegrammUngueltigError):
        felder_lesen(BEISPIEL[:laenge])


def test_unbekanntes_feld_wird_trotz_gueltiger_pruefsumme_abgelehnt() -> None:
    with pytest.raises(TelegrammUngueltigError, match="unbekanntes Feld 0x01"):
        felder_lesen(mit_ersetzten_feldern(BEISPIEL, {UNBEKANNTE_KENNUNG: b"\x00"}))


def test_abgeschnittenes_letztes_feld_wird_trotz_gueltiger_pruefsumme_abgelehnt() -> None:
    letztes_feld = list(felder_lesen(BEISPIEL))[-1]

    with pytest.raises(TelegrammUngueltigError, match="abgeschnitten"):
        felder_lesen(mit_ersetzten_feldern(BEISPIEL, {letztes_feld: b""}))


def test_ersetztes_feld_aendert_nur_dieses_feld() -> None:
    geaendert = mit_ersetzten_feldern(BEISPIEL, {LADESTAND: b"\x2a"})

    assert felder_lesen(geaendert) == felder_lesen(BEISPIEL) | {LADESTAND: b"\x2a"}
