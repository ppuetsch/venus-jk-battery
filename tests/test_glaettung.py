from math import exp

import pytest

from venus_jk_battery.glaettung import Anstiegsbremse, Glaettung


def test_nach_einer_zeitkonstante_sind_63_prozent_erreicht() -> None:
    glaettung = Glaettung(zeitkonstante=20)
    glaettung.aufnehmen(100, 0)

    glaettung.aufnehmen(110, 50)
    glaettung.aufnehmen(120, 50)

    assert glaettung.wert == pytest.approx(50 * (1 - exp(-1)))


def test_vor_dem_ersten_wert_ist_die_glaettung_null() -> None:
    assert Glaettung(zeitkonstante=20).wert == 0


def test_bremse_rechnet_mit_der_vergangenen_zeit() -> None:
    bremse = Anstiegsbremse(anstieg_je_sekunde=3)
    bremse.begrenzen(100, 10)

    assert bremse.begrenzen(104, 100) == 22
    assert bremse.begrenzen(105, 5) == 5
