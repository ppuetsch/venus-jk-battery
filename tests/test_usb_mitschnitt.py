import pytest

pytest.importorskip("fcntl", reason="usbmon gibt es nur unter Linux")

from usb_mitschnitt import EREIGNISKOPF, POSITION_GERAETENUMMER, UEBERTRAGUNG_BULK, UsbEreignis

GERAET = 6
ENDPUNKT_AUSGANG = 0x02
ENDPUNKT_EINGANG = 0x82


def rohereignis(art: str, endpunkt: int, daten: bytes, uebertragungsart: int = UEBERTRAGUNG_BULK) -> bytes:
    kopf = (
        1,
        ord(art),
        uebertragungsart,
        endpunkt,
        GERAET,
        1,
        0,
        0,
        1000,
        500_000,
        0,
        len(daten),
        len(daten),
        bytes(8),
    )
    return EREIGNISKOPF.pack(*kopf) + daten


def test_kopf_hat_die_laenge_und_geraeteposition_des_kernels() -> None:
    assert EREIGNISKOPF.size == 48
    assert rohereignis("S", ENDPUNKT_AUSGANG, b"")[POSITION_GERAETENUMMER] == GERAET


def test_abgeschickte_daten_sind_eine_anfrage() -> None:
    ereignis = UsbEreignis.aus_rohdaten(rohereignis("S", ENDPUNKT_AUSGANG, b"\x4e\x57"))

    assert ereignis.ist_anfrage_an_bms()
    assert not ereignis.ist_antwort_vom_bms()
    assert (ereignis.geraet, ereignis.zeit, ereignis.daten) == (GERAET, 1000.5, b"\x4e\x57")


def test_abgeschlossenes_lesen_ist_eine_antwort() -> None:
    ereignis = UsbEreignis.aus_rohdaten(rohereignis("C", ENDPUNKT_EINGANG, b"\x4e\x57"))

    assert ereignis.ist_antwort_vom_bms()
    assert not ereignis.ist_anfrage_an_bms()


@pytest.mark.parametrize(
    "rohdaten",
    [
        rohereignis("C", ENDPUNKT_AUSGANG, b"\x01"),
        rohereignis("S", ENDPUNKT_EINGANG, b"\x01"),
        rohereignis("C", ENDPUNKT_EINGANG, b""),
        rohereignis("C", ENDPUNKT_EINGANG, b"\x01", uebertragungsart=1),
    ],
)
def test_alles_andere_ist_weder_anfrage_noch_antwort(rohdaten: bytes) -> None:
    ereignis = UsbEreignis.aus_rohdaten(rohdaten)

    assert not ereignis.ist_anfrage_an_bms()
    assert not ereignis.ist_antwort_vom_bms()
