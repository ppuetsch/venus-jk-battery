from dataclasses import replace

import pytest
from bausteine import ALT_LF304, NEU_LF304, NEU_MB31, PACKS, RUHIG, drei_packs, lage, mit_strom, mit_zelle

from venus_jk_battery.lage import Lage, Victronwerte
from venus_jk_battery.messung import Messung
from venus_jk_battery.packs import Pack
from venus_jk_battery.stromgrenzen import Grenzwertrechnung, Stromgrenzen, ladegrenzen_je_pack

ANTEIL_JE_PACK_BEI_DREI = 0.4
ANTEIL_JE_PACK_BEI_ZWEIEN = 0.6
MB31_NACH_DATENBLATT = 0.8 * 0.5 * 1004.8 / 3.32


def grenzen(augenblick: Lage) -> Stromgrenzen:
    return Grenzwertrechnung().berechnen(augenblick)


def ohne(ausgefallenes: Pack) -> dict[Pack, Messung]:
    return {pack: RUHIG for pack in PACKS if pack is not ausgefallenes}


def intern_abgeschaltet(pack: Pack) -> dict[Pack, Messung]:
    return drei_packs() | {pack: replace(RUHIG, laden_frei=False, entladen_frei=False)}


def test_alle_packs_gesund_erreichen_die_gesamtgrenze() -> None:
    assert grenzen(lage(drei_packs())) == Stromgrenzen(laden=300, entladen=300)


@pytest.mark.parametrize("pack", [ALT_LF304, NEU_MB31])
@pytest.mark.parametrize("sichtbar", [True, False])
def test_ausfall_an_der_sammelschiene_senkt_auf_100_ampere_je_pack(pack: Pack, sichtbar: bool) -> None:
    ausgefallen = lage(intern_abgeschaltet(pack)) if sichtbar else lage(ohne(pack), getrennte=[pack])

    ergebnis = grenzen(ausgefallen)

    assert (ergebnis.laden, ergebnis.entladen) == pytest.approx((100 / ANTEIL_JE_PACK_BEI_ZWEIEN,) * 2)


def test_ausfall_des_mittleren_packs_laesst_jedem_pack_seine_volle_grenze() -> None:
    erwartet = MB31_NACH_DATENBLATT / ANTEIL_JE_PACK_BEI_ZWEIEN

    assert grenzen(lage(intern_abgeschaltet(NEU_LF304))).entladen == pytest.approx(erwartet)


def test_nur_ladeseitig_gesperrtes_pack_entlaedt_weiter_mit() -> None:
    packs = drei_packs() | {ALT_LF304: replace(RUHIG, laden_frei=False)}

    ergebnis = grenzen(lage(packs))

    assert (ergebnis.laden, ergebnis.entladen) == pytest.approx((100 / ANTEIL_JE_PACK_BEI_ZWEIEN, 300))


def test_ladegrenze_je_pack_folgt_dem_eigenen_datenblatt() -> None:
    bei_zehn_grad = replace(RUHIG, zelltemperaturen=(10, 10), ladestand=70)

    grenzen_je_pack = ladegrenzen_je_pack(lage(drei_packs(bei_zehn_grad)))

    assert grenzen_je_pack[ALT_LF304] == grenzen_je_pack[NEU_LF304] == pytest.approx(0.8 * 0.37 * 304)
    assert grenzen_je_pack[NEU_MB31] == pytest.approx(0.8 * 0.3 * 1004.8 / 3.32)


def test_gesperrtes_pack_darf_nichts_laden_und_stummes_fehlt() -> None:
    packs = {ALT_LF304: replace(RUHIG, laden_frei=False), NEU_LF304: RUHIG}

    grenzen_je_pack = ladegrenzen_je_pack(lage(packs, stumme={NEU_MB31: 0}))

    assert grenzen_je_pack == {ALT_LF304: 0, NEU_LF304: 100}


def test_stummes_pack_halbiert_nur_das_laden() -> None:
    stumm = lage(ohne(NEU_MB31), stumme={NEU_MB31: 0})

    assert grenzen(stumm) == Stromgrenzen(laden=150, entladen=300)


@pytest.mark.parametrize(("dauer", "laden"), [(3599, 150), (3600, 0)])
def test_nach_einer_stunde_stumm_endet_das_laden(dauer: int, laden: int) -> None:
    stumm = lage(ohne(NEU_MB31), jetzt=dauer, stumme={NEU_MB31: 0})

    assert grenzen(stumm) == Stromgrenzen(laden=laden, entladen=300)


@pytest.mark.parametrize(("sekunden", "entladen"), [(1, 300), (299, 300), (300, 0)])
def test_ohne_jede_antwort_endet_erst_das_laden_dann_das_entladen(sekunden: int, entladen: int) -> None:
    rechnung = Grenzwertrechnung()
    rechnung.berechnen(lage(drei_packs()))

    stumm = lage({}, jetzt=sekunden, stumme=dict.fromkeys(PACKS, 1))

    assert rechnung.berechnen(stumm) == Stromgrenzen(laden=0, entladen=entladen)


def test_vor_der_ersten_antwort_fliesst_nichts() -> None:
    assert grenzen(lage({}, stumme=dict.fromkeys(PACKS, 0))) == Stromgrenzen(laden=0, entladen=0)


def test_sind_alle_packs_gesperrt_fliesst_nichts() -> None:
    gesperrt = replace(RUHIG, laden_frei=False, entladen_frei=False)

    assert grenzen(lage(drei_packs(gesperrt))) == Stromgrenzen(laden=0, entladen=0)


def test_das_kaelteste_pack_begrenzt_ueber_seinen_anteil() -> None:
    packs = drei_packs() | {ALT_LF304: replace(RUHIG, zelltemperaturen=(5, 25))}

    datenblatt = 0.25 * 304 * 0.8
    assert grenzen(lage(packs)).laden == pytest.approx(datenblatt / ANTEIL_JE_PACK_BEI_DREI)


@pytest.mark.parametrize(("zelle", "anteil"), [(3.45, 1), (3.50, 0.05), (3.55, 0), (3.65, 0)])
def test_hohe_zelle_bremst_das_laden(zelle: float, anteil: float) -> None:
    packs = drei_packs() | {NEU_LF304: mit_zelle(zelle)}

    assert grenzen(lage(packs)).laden == pytest.approx(min(300, 135 * anteil / ANTEIL_JE_PACK_BEI_DREI))


@pytest.mark.parametrize(("zelle", "anteil"), [(3.13, 1), (3.12, 0.06), (3.00, 0), (2.5, 0)])
def test_niedrige_zelle_bremst_das_entladen(zelle: float, anteil: float) -> None:
    packs = drei_packs() | {NEU_LF304: mit_zelle(zelle)}

    assert grenzen(lage(packs)).entladen == pytest.approx(min(300, 135 * anteil / ANTEIL_JE_PACK_BEI_DREI))


@pytest.mark.parametrize("grad", [-5, 0, 5, 14, 40])
def test_kaelte_bremst_das_entladen_nicht_mehr(grad: int) -> None:
    messung = replace(RUHIG, zelltemperaturen=(grad, grad))

    assert grenzen(lage(drei_packs(messung))).entladen == 300


def test_strenger_frost_begrenzt_das_entladen_nach_datenblatt() -> None:
    messung = replace(RUHIG, zelltemperaturen=(-20, -20))

    # Angezeigte −20 °C können bis −21 °C sein.
    lf304_bei_minus_21 = 0.8 * 304 * (0.5 - 0.025)
    assert grenzen(lage(drei_packs(messung))).entladen == pytest.approx(
        min(lf304_bei_minus_21, 0.9 * MB31_NACH_DATENBLATT) / ANTEIL_JE_PACK_BEI_DREI
    )


@pytest.mark.parametrize(("grad", "anteil"), [(45, 0.5), (50, 0)])
def test_hitze_bremst_das_entladen_wie_bisher(grad: int, anteil: float) -> None:
    heiss = {ALT_LF304: replace(RUHIG, zelltemperaturen=(25, grad))}

    assert grenzen(lage(drei_packs() | heiss)).entladen == pytest.approx(135 * anteil / ANTEIL_JE_PACK_BEI_DREI)


def test_das_unguenstigste_sichtbare_pack_steht_fuer_das_stumme() -> None:
    kalt = replace(RUHIG, zelltemperaturen=(5, 5))
    packs = {ALT_LF304: kalt, NEU_LF304: RUHIG}
    mb31_bei_5_grad = 0.8 * 0.12 * 1004.8 / 3.32

    gerechnet = grenzen(lage(packs, stumme={NEU_MB31: 0})).laden

    assert gerechnet == pytest.approx(0.5 * mb31_bei_5_grad / ANTEIL_JE_PACK_BEI_DREI)


def test_kein_pack_ueberschreitet_seine_grenze_bei_schiefer_aufteilung() -> None:
    rechnung = Grenzwertrechnung()
    packs = {ALT_LF304: mit_strom(-60), NEU_MB31: mit_strom(-20), NEU_LF304: mit_strom(-20)}
    for jetzt in range(120):
        ergebnis = rechnung.berechnen(lage(packs, jetzt=jetzt))

    assert ergebnis.entladen * 0.6 == pytest.approx(135)


def test_verborgener_strom_zaehlt_als_anteil_der_stummen() -> None:
    rechnung = Grenzwertrechnung()
    packs = {ALT_LF304: mit_strom(-20), NEU_LF304: mit_strom(-20)}
    for jetzt in range(120):
        ergebnis = rechnung.berechnen(
            lage(packs, jetzt=jetzt, stumme={NEU_MB31: 0}, victron=Victronwerte(spannung=53, strom=-100))
        )

    assert ergebnis.entladen * 0.6 == pytest.approx(MB31_NACH_DATENBLATT)
