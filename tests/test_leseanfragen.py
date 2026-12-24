import pytest
from leseanfragen import GEFAEHRLICHE_KENNUNGEN, feld_lesen, modbus_crc, modbus_register_lesen

from venus_jk_battery.leseanfrage import alles_lesen

ANFRAGE_DES_ALTEN_TREIBERS = bytes.fromhex("4e5700130000000006030000000000006800000129")
MODBUS_BEISPIEL_AUS_DER_HERSTELLERDOKU = bytes.fromhex("010300050002d40a")


def test_alles_lesen_entspricht_der_anfrage_des_alten_treibers() -> None:
    assert alles_lesen() == ANFRAGE_DES_ALTEN_TREIBERS


def test_feld_lesen_nutzt_lesebefehl_und_kennung() -> None:
    assert feld_lesen(0x85)[8:12] == bytes([0x03, 0x03, 0x00, 0x85])


@pytest.mark.parametrize("kennung", GEFAEHRLICHE_KENNUNGEN)
def test_kennungen_mit_nebenwirkung_werden_abgelehnt(kennung: int) -> None:
    with pytest.raises(ValueError, match="löst eine Aktion"):
        feld_lesen(kennung)


def test_modbus_anfrage_entspricht_dem_beispiel_der_herstellerdoku() -> None:
    assert modbus_register_lesen(1, 5, 2) == MODBUS_BEISPIEL_AUS_DER_HERSTELLERDOKU


def test_modbus_crc_ueber_eine_antwort_der_herstellerdoku() -> None:
    assert modbus_crc(bytes.fromhex("01030411223344")) == bytes.fromhex("4bc6")
