from dataclasses import replace

import pytest
from bausteine import ALT_LF304, NEU_LF304, NEU_MB31, PACKS, RUHIG, Anlage, mit_strom


def test_gesunde_anlage_ist_eine_batterie() -> None:
    anlage = Anlage()
    anlage.strom(90)

    stand = anlage.laufen(120)

    assert (stand.strom, stand.spannung, stand.ladestand) == pytest.approx((90, 53.12, 50))
    assert (stand.ladegrenze, stand.entladegrenze, stand.kapazitaet_ah) == (300, 300, 922)
    assert stand.alarme == {}


def test_einzelne_verpasste_antworten_aendern_nichts() -> None:
    anlage = Anlage()
    anlage.laufen(10)
    anlage.stumm = {NEU_MB31}

    assert anlage.laufen(5).lage.alle_antworten()
    assert not anlage.laufen(1).lage.alle_antworten()


def test_stummes_pack_mit_strom_bleibt_eine_stunde_verbunden() -> None:
    anlage = Anlage()
    anlage.strom(90)
    anlage.laufen(120)
    anlage.stumm = {NEU_MB31}

    stand = anlage.laufen(3600)
    assert (stand.ladegrenze, stand.strom) == pytest.approx((150, 90))
    assert stand.alarme == {"BmsCable": 1}
    assert stand.lage.stumme.keys() == {NEU_MB31}
    stand = anlage.laufen(10)
    assert (stand.ladegrenze, stand.entladegrenze) == (0, 300)


def test_stummes_pack_ohne_strom_gilt_nach_einer_minute_als_getrennt() -> None:
    anlage = Anlage()
    anlage.stumm = anlage.getrennt = {NEU_MB31}
    anlage.strom(90)
    anlage.laufen(30)
    assert anlage.laufen(1).lage.stumme

    stand = anlage.laufen(300)

    assert stand.lage.getrennte == {NEU_MB31}
    assert stand.ladegrenze == pytest.approx(200)
    assert stand.kapazitaet_ah == 608
    assert anlage.laufen(4000).ladegrenze == pytest.approx(200)


def test_im_leerlauf_bleibt_das_stumme_pack_vorsichtshalber_verbunden() -> None:
    anlage = Anlage()
    anlage.stumm = anlage.getrennt = {NEU_MB31}
    anlage.strom(8)

    assert anlage.laufen(300).lage.stumme.keys() == {NEU_MB31}


def test_ohne_victronwerte_gibt_es_kein_urteil_ueber_getrennte_packs() -> None:
    anlage = Anlage()
    anlage.victron_erreichbar = False
    anlage.stumm = anlage.getrennt = {NEU_MB31}
    anlage.strom(90)

    assert anlage.laufen(300).lage.stumme.keys() == {NEU_MB31}


def test_getrenntes_pack_das_wieder_strom_fuehrt_faellt_auf() -> None:
    anlage = Anlage()
    anlage.stumm = anlage.getrennt = {NEU_MB31}
    anlage.strom(90)
    anlage.laufen(120)
    anlage.getrennt = set()
    anlage.strom(90)

    stand = anlage.laufen(10)

    assert stand.lage.stumme.keys() == {NEU_MB31}
    assert stand.ladegrenze <= 150


def test_zurueckgekehrtes_pack_zaehlt_sofort_wieder() -> None:
    anlage = Anlage()
    anlage.laufen(10)
    anlage.stumm = {NEU_MB31}
    anlage.laufen(60)
    anlage.stumm = set()

    assert anlage.laufen(1).lage.alle_antworten()
    assert anlage.laufen(60).ladegrenze == 300


def test_ohne_jede_antwort_endet_laden_sofort_und_entladen_nach_fuenf_minuten() -> None:
    anlage = Anlage()
    anlage.laufen(10)
    anlage.stumm = set(PACKS)

    stand = anlage.laufen(6)
    assert (stand.ladegrenze, stand.entladegrenze, stand.alarme) == (0, 300, {"BmsCable": 2})
    assert anlage.laufen(290).entladegrenze == 300
    assert anlage.laufen(10).entladegrenze == 0


def test_grenzen_steigen_langsam_und_fallen_sofort() -> None:
    anlage = Anlage()
    anlage.laufen(10)
    kalt = replace(RUHIG, zelltemperaturen=(5, 5))
    anlage.messungen[ALT_LF304] = kalt
    gesenkt = anlage.laufen(1).ladegrenze
    anlage.messungen[ALT_LF304] = RUHIG

    assert gesenkt == pytest.approx(152)
    assert anlage.laufen(1).ladegrenze == pytest.approx(155)


def test_ladestand_springt_nicht_wenn_ein_pack_verstummt() -> None:
    anlage = Anlage()
    anlage.messungen[NEU_MB31] = replace(RUHIG, ladestand=80)
    vorher = anlage.laufen(10).ladestand
    anlage.stumm = {NEU_MB31}

    assert anlage.laufen(10).ladestand == pytest.approx(vorher)

    for pack in (ALT_LF304, NEU_LF304):
        anlage.messungen[pack] = replace(RUHIG, ladestand=55)
    assert anlage.laufen(1).ladestand == pytest.approx((608 * 55 + 314 * 85) / 922)


def test_alarme_aller_packs_mit_der_hoechsten_stufe() -> None:
    anlage = Anlage()
    anlage.messungen[ALT_LF304] = replace(RUHIG, alarme={"LowSoc": 1})
    anlage.messungen[NEU_MB31] = replace(RUHIG, alarme={"LowSoc": 2, "HighVoltage": 2})

    assert anlage.laufen(1).alarme == {"LowSoc": 2, "HighVoltage": 2}


def test_zwei_verstummte_packs_halten_das_entladen_nicht_auf() -> None:
    """Am 24.12.2026 waren zwei Datenstecker zwei Stunden lang abgezogen. Venus sperrte Laden und Entladen."""
    anlage = Anlage()
    anlage.strom(-60)
    anlage.laufen(120)
    anlage.stumm = {NEU_MB31, NEU_LF304}

    stand = anlage.laufen(7200)

    assert stand.lage.stumme.keys() == {NEU_MB31, NEU_LF304}
    assert stand.strom == pytest.approx(-60)
    assert stand.entladegrenze == pytest.approx(150)
    assert stand.ladegrenze == 0


def test_kurze_messabweichung_macht_aus_einem_getrennten_pack_kein_verbundenes() -> None:
    """Victron und die BMS messen nicht gleichzeitig, bei Lastwechseln weichen sie kurz bis 19 A ab."""
    anlage = Anlage()
    anlage.stumm = anlage.getrennt = {NEU_MB31}
    anlage.strom(90)
    anlage.laufen(120)

    anlage.abweichung_am_victron = 9
    assert anlage.laufen(2).lage.getrennte == {NEU_MB31}
    assert anlage.laufen(60).lage.getrennte == set()


@pytest.mark.parametrize("gesamtstrom", [*range(-60, 0, 5), *range(5, 65, 5)])
@pytest.mark.parametrize("abweichung", [-4.2, 4.2])
def test_doppelte_messabweichung_laesst_kein_verbundenes_pack_getrennt_erscheinen(
    gesamtstrom: int, abweichung: float
) -> None:
    """Gemessen sind höchstens 2,1 A geglättet und mindestens 30 % Stromanteil je Pack."""
    anlage = Anlage()
    for pack, anteil in {ALT_LF304: 0.35, NEU_MB31: 0.30, NEU_LF304: 0.35}.items():
        anlage.messungen[pack] = mit_strom(anteil * gesamtstrom)
    anlage.stumm = {NEU_MB31}
    anlage.abweichung_am_victron = abweichung

    assert anlage.laufen(120).lage.getrennte == set()


def test_verstummt_ein_weiteres_pack_beginnt_die_beobachtung_neu() -> None:
    anlage = Anlage()
    anlage.stumm = {NEU_MB31}
    anlage.strom(90)
    anlage.laufen(120)
    anlage.getrennt = {NEU_MB31, NEU_LF304}
    anlage.strom(90)
    anlage.stumm = {NEU_MB31, NEU_LF304}

    assert anlage.laufen(60).lage.stumme.keys() == {NEU_MB31, NEU_LF304}
    assert anlage.laufen(60).lage.getrennte == {NEU_MB31, NEU_LF304}
