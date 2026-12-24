import json
from dataclasses import asdict

import pytest
from telegramm_bauen import mit_ersetzten_feldern
from testfaelle import AUFGEZEICHNET, REFERENZ, SYNTHETISCH, telegramme_laden

from venus_jk_battery.messung import LADESTAND, SPANNUNG, Messung, MessungUnplausibelError, messung_lesen
from venus_jk_battery.packs import ALT_LF304, PackUnbekanntError, pack_erkennen
from venus_jk_battery.telegramm import ZELLSPANNUNGEN, TelegrammUngueltigError

TELEGRAMME = telegramme_laden(AUFGEZEICHNET) | telegramme_laden(SYNTHETISCH)
REFERENZWERTE = {
    zeile["fall"]: zeile["werte"] for zeile in map(json.loads, REFERENZ.read_text(encoding="utf-8").splitlines())
}
GUELTIGE = [fall for fall, werte in REFERENZWERTE.items() if werte is not None]
DEFEKTE = [fall for fall, werte in REFERENZWERTE.items() if werte is None]
VORLAGE = TELEGRAMME["alt_lf304/entladen/01"]
SCHUTZCHIP_ALARM = "InternalFailure"
NAMEN_IM_ALTEN_TREIBER = {"Alt LF304": "Alt LF304", "Neu MB31": "Neu MB310", "Neu LF304": "Neu LF304"}


def alarme_wie_in_der_referenz(messung: Messung) -> dict[str, int]:
    """Den Schutzchip-Alarm kannte der alte Treiber nicht."""
    return {name: stufe for name, stufe in messung.alarme.items() if name != SCHUTZCHIP_ALARM}


def victron_name(name: str) -> str:
    return "".join(teil.capitalize() for teil in name.split("_"))


@pytest.mark.parametrize("fall", GUELTIGE)
def test_messwerte_entsprechen_der_referenz(fall: str) -> None:
    messung = messung_lesen(TELEGRAMME[fall])
    referenz = REFERENZWERTE[fall]
    erwartet = {name: wert for name, wert in referenz.items() if name in asdict(messung) and name != "alarme"}

    assert {name: asdict(messung)[name] for name in erwartet} == {
        **erwartet,
        "zellspannungen": tuple(erwartet["zellspannungen"]),
    }
    assert messung.zelltemperaturen == (referenz["temperatur_1"], referenz["temperatur_2"])
    assert alarme_wie_in_der_referenz(messung) == {
        victron_name(name): stufe for name, stufe in referenz["alarme"].items() if stufe
    }


@pytest.mark.parametrize("fall", GUELTIGE)
def test_pack_wird_am_inhalt_erkannt(fall: str) -> None:
    pack = pack_erkennen(messung_lesen(TELEGRAMME[fall]))

    assert NAMEN_IM_ALTEN_TREIBER[pack.name] == REFERENZWERTE[fall]["pack"]


@pytest.mark.parametrize("fall", DEFEKTE)
def test_defekte_telegramme_werden_verworfen(fall: str) -> None:
    with pytest.raises(TelegrammUngueltigError):
        messung_lesen(TELEGRAMME[fall])


@pytest.mark.parametrize("fall", [fall for fall in TELEGRAMME if fall.startswith("alarm/schutzchip")])
def test_schutzchip_wird_gemeldet(fall: str) -> None:
    assert messung_lesen(TELEGRAMME[fall]).alarme == {SCHUTZCHIP_ALARM: 1}


@pytest.mark.parametrize(
    "ersatz",
    [
        {LADESTAND: bytes([101])},
        {ZELLSPANNUNGEN: bytes([3, 1]) + (3300).to_bytes(2, "big")},
        {ZELLSPANNUNGEN: bytes([48]) + b"".join(bytes([nummer, 0, 0]) for nummer in range(1, 17))},
        {ZELLSPANNUNGEN: bytes([48]) + b"".join(bytes([nummer, 0x20, 0]) for nummer in range(1, 17))},
    ],
    ids=["ladestand", "eine_zelle", "null_volt", "acht_volt"],
)
def test_unplausible_werte_verwerfen_das_telegramm(ersatz: dict[int, bytes]) -> None:
    with pytest.raises(MessungUnplausibelError):
        messung_lesen(mit_ersetzten_feldern(VORLAGE, ersatz))


def test_ein_fehlendes_feld_verwirft_das_telegramm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("venus_jk_battery.messung.felder_lesen", lambda _telegramm: {SPANNUNG: b"\x14\xb4"})

    with pytest.raises(MessungUnplausibelError, match="0x79"):
        messung_lesen(VORLAGE)


def test_unbekanntes_pack_wird_abgelehnt() -> None:
    fremdes = mit_ersetzten_feldern(VORLAGE, {0xAA: (100).to_bytes(4, "big")})

    assert pack_erkennen(messung_lesen(VORLAGE)) is ALT_LF304
    with pytest.raises(PackUnbekanntError):
        pack_erkennen(messung_lesen(fremdes))
