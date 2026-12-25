from math import exp

import pytest
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.stromanteile import Stromanteile

DREI = {"a": 1, "b": 1, "c": 1}


def gemessen(stroeme: dict[str, float], sekunden: int = 120) -> Stromanteile:
    anteile = Stromanteile()
    for jetzt in range(sekunden):
        anteile.aufnehmen(jetzt, dict.fromkeys(stroeme, 1), stroeme)
    return anteile


def test_ohne_messung_gilt_der_gleichanteil_mit_zuschlag() -> None:
    assert gemessen({"a": 1, "b": 1, "c": 1}).anteil("a") == pytest.approx(0.4)


def test_ein_einzelnes_pack_traegt_alles() -> None:
    assert gemessen({"a": 1}).anteil("a") == 1


def test_gemessener_anteil_ersetzt_die_annahme() -> None:
    anteile = gemessen({"a": 47, "b": 28, "c": 25})

    assert [anteile.anteil(name) for name in "abc"] == pytest.approx([0.47, 0.28, 0.25])


def test_kurze_messung_zaehlt_noch_nicht() -> None:
    assert gemessen({"a": 47, "b": 28, "c": 25}, sekunden=59).anteil("a") == pytest.approx(0.4)


def test_ein_kaum_belastetes_pack_behaelt_einen_mindestanteil() -> None:
    assert gemessen({"a": 100, "b": 100, "c": 0}).anteil("c") == pytest.approx(1 / 6)


def test_kleiner_strom_laesst_die_letzte_messung_stehen() -> None:
    anteile = gemessen({"a": 47, "b": 28, "c": 25})
    anteile.aufnehmen(500, DREI, {"a": 0, "b": 5, "c": 0})

    assert anteile.anteil("a") == pytest.approx(0.47)


def test_nach_einer_pause_verdraengt_ein_schiefer_wert_nicht_die_messung() -> None:
    """Am 25.12.2026 fiel die Entladegrenze so bei einem Lastsprung von 300 auf 248 A."""
    anteile = gemessen({"a": 33, "b": 33, "c": 34})
    anteile.aufnehmen(500, DREI, {"a": 3, "b": 3, "c": 3})
    anteile.aufnehmen(1000, DREI, {"a": 14, "b": 4, "c": 3})

    assert anteile.anteil("a") == pytest.approx(0.33)


def test_nach_einer_pause_zaehlen_neue_werte_mit_ihrer_dauer() -> None:
    anteile = gemessen({"a": 20, "b": 40, "c": 40})
    anteile.aufnehmen(500, DREI, {"a": 0, "b": 0, "c": 0})
    for jetzt in range(1000, 1031):
        anteile.aufnehmen(jetzt, DREI, {"a": 40, "b": 30, "c": 30})

    gewicht_des_neuen = 1 - exp(-1)
    assert anteile.anteil("a") == pytest.approx(0.2 + 0.2 * gewicht_des_neuen)


@pytest.mark.parametrize(("pause", "anteil"), [(3600, 0.47), (3601, 0.4)])
def test_messung_verfaellt_nach_einer_stunde(pause: int, anteil: float) -> None:
    anteile = gemessen({"a": 47, "b": 28, "c": 25}, sekunden=120)
    anteile.aufnehmen(119 + pause, DREI, {"a": 0, "b": 0, "c": 0})

    assert anteile.anteil("a") == pytest.approx(anteil)


def test_andere_packs_verwerfen_die_messung() -> None:
    anteile = gemessen({"a": 47, "b": 28, "c": 25})
    anteile.aufnehmen(500, {"a": 1, "b": 1}, {"a": 50, "b": 50})

    assert anteile.anteil("a") == pytest.approx(0.6)


@given(st.lists(st.floats(0, 135), min_size=3, max_size=3).filter(lambda stroeme: sum(stroeme) >= 20))
def test_anteile_unterschaetzen_nie_die_messung(stroeme: list[float]) -> None:
    anteile = gemessen(dict(zip("abc", stroeme, strict=True)))

    for name, strom in zip("abc", stroeme, strict=True):
        assert anteile.anteil(name) >= strom / sum(stroeme) - 1e-9
