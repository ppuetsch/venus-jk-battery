from dataclasses import replace

import pytest
from bausteine import ALT_LF304, NEU_LF304, NEU_MB31, RUHIG, drei_packs, lage

from venus_jk_battery.ladestand import Ladestandsschaetzung
from venus_jk_battery.messung import Messung


def geladen(prozent: float) -> Messung:
    return replace(RUHIG, ladestand=prozent)


@pytest.mark.parametrize(("vorher", "nachher", "stummes_pack"), [(50, 60, 100), (50, 30, 0)])
def test_geschaetzter_ladestand_bleibt_zwischen_0_und_100(vorher: int, nachher: int, stummes_pack: int) -> None:
    schaetzung = Ladestandsschaetzung()
    anfang = 95 if nachher > vorher else 5
    schaetzung.berechnen(lage(drei_packs(geladen(vorher)) | {NEU_MB31: geladen(anfang)}))

    sichtbare = {ALT_LF304: geladen(nachher), NEU_LF304: geladen(nachher)}
    ergebnis = schaetzung.berechnen(lage(sichtbare, stumme={NEU_MB31: 0}))

    assert ergebnis == pytest.approx((608 * nachher + 314 * stummes_pack) / 922)


def test_ohne_jede_antwort_bleibt_der_letzte_ladestand() -> None:
    schaetzung = Ladestandsschaetzung()
    schaetzung.berechnen(lage(drei_packs(geladen(70))))

    assert schaetzung.berechnen(lage({}, stumme={ALT_LF304: 0, NEU_MB31: 0, NEU_LF304: 0})) == 70


def test_nie_gesehenes_pack_zaehlt_nicht_mit() -> None:
    assert Ladestandsschaetzung().berechnen(lage({ALT_LF304: geladen(70)}, stumme={NEU_MB31: 0})) == 70


def test_zuvor_getrenntes_pack_rechnet_mit_seinem_letzten_ladestand_weiter() -> None:
    schaetzung = Ladestandsschaetzung()
    schaetzung.berechnen(lage(drei_packs(geladen(70))))
    sichtbare = {ALT_LF304: geladen(70), NEU_LF304: geladen(70)}
    schaetzung.berechnen(lage(sichtbare, getrennte=[NEU_MB31]))

    assert schaetzung.berechnen(lage(sichtbare, stumme={NEU_MB31: 0})) == 70
