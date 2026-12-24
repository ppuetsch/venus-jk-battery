"""Erzeugt aus einem echten Telegramm die Fälle, die an der Anlage nicht gefahrlos auftreten können."""

from collections.abc import Sequence

from telegramm_bauen import mit_ersetzten_feldern
from testfaelle import AUFGEZEICHNET, SYNTHETISCH, Telegramme, telegramme_laden, telegramme_schreiben

from venus_jk_battery.telegramm import ENDEKENNUNG, POSITION_ENDEKENNUNG, ZELLSPANNUNGEN, Feldkennung

VORLAGE = "neu_mb31/entladen/01"
ZELLENZAHL = 16
RUHESPANNUNG_MV = 3320

TEMPERATUR_MOSFET = 0x80
TEMPERATUR_1 = 0x81
TEMPERATUR_2 = 0x82
STROM = 0x84
LADESTAND = 0x85
ALARME = 0x8B
SCHALTZUSTAND = 0x8C

LADERICHTUNG = 0x8000
ALARMBITS = {
    "ladestand_niedrig": 0,
    "mosfet_heiss": 1,
    "ueberspannung": 2,
    "unterspannung": 3,
    "batterie_heiss": 4,
    "ladestrom_hoch": 5,
    "entladestrom_hoch": 6,
    "zelldifferenz": 7,
    "gehaeuse_heiss": 8,
    "batterie_kalt": 9,
    "zelle_ueberspannung": 10,
    "zelle_unterspannung": 11,
    "schutzchip_a": 12,
    "schutzchip_b": 13,
}


def zahl(wert: int) -> bytes:
    return wert.to_bytes(2, "big")


def temperatur(grad: int) -> bytes:
    """Das Protokoll überträgt −1 °C als 101 und −40 °C als 140."""
    return zahl(grad if grad >= 0 else 100 - grad)


def strom(ampere: float) -> bytes:
    """Positiv ist Laden, wie bei Victron."""
    hundertstel = round(abs(ampere) * 100)
    return zahl(hundertstel | LADERICHTUNG if ampere > 0 else hundertstel)


def zellspannungen(millivolt: Sequence[int]) -> bytes:
    eintraege = b"".join(bytes([nummer]) + zahl(wert) for nummer, wert in enumerate(millivolt, start=1))
    return bytes([len(eintraege)]) + eintraege


def eine_zelle_weicht_ab(millivolt: int) -> bytes:
    return zellspannungen([RUHESPANNUNG_MV] * (ZELLENZAHL - 1) + [millivolt])


def alarmfaelle(vorlage: bytes) -> Telegramme:
    """Der alte Treiber ordnet Temperaturalarme je nach Stromrichtung verschieden zu, daher beide Richtungen."""
    return {
        f"alarm/{name}/{richtung}": mit_ersetzten_feldern(vorlage, {ALARME: zahl(1 << bit), STROM: strom(ampere)})
        for name, bit in ALARMBITS.items()
        for richtung, ampere in (("laden", 50.0), ("entladen", -50.0))
    }


def messwertfaelle(vorlage: bytes) -> Telegramme:
    ersatz: dict[str, dict[Feldkennung, bytes]] = {
        **{
            f"temperatur/{grad}": {
                TEMPERATUR_MOSFET: temperatur(20),
                TEMPERATUR_1: temperatur(grad),
                TEMPERATUR_2: temperatur(15),
            }
            for grad in (-20, -10, -1, 0, 5, 55, 98, 99, 100)
        },
        **{f"strom/{ampere}": {STROM: strom(ampere)} for ampere in (-200.0, -0.01, 0.0, 0.01, 150.0)},
        **{f"ladestand/{prozent}": {LADESTAND: bytes([prozent])} for prozent in (0, 1, 99, 100)},
        **{f"zelle/{wert}_mv": {ZELLSPANNUNGEN: eine_zelle_weicht_ab(wert)} for wert in (2500, 3450, 3500, 3650, 3800)},
        **{f"schaltzustand/{bits:04b}": {SCHALTZUSTAND: zahl(bits)} for bits in range(16)},
    }
    return {fall: mit_ersetzten_feldern(vorlage, felder) for fall, felder in ersatz.items()}


def gekipptes_bit(telegramm: bytes, position: int) -> bytes:
    gestoert = bytearray(telegramm)
    gestoert[position] ^= 0x01
    return bytes(gestoert)


def defekte_faelle(vorlage: bytes) -> Telegramme:
    haelfte = len(vorlage) // 2
    return {
        "defekt/leer": b"",
        "defekt/nur_startkennung": vorlage[:2],
        "defekt/abgeschnitten_halb": vorlage[:haelfte],
        "defekt/letztes_byte_fehlt": vorlage[:-1],
        "defekt/anfang_fehlt": vorlage[haelfte:],
        "defekt/startkennung_gestoert": gekipptes_bit(vorlage, 0),
        "defekt/zellspannung_gestoert": gekipptes_bit(vorlage, 14),
        "defekt/endekennung_gestoert": gekipptes_bit(vorlage, POSITION_ENDEKENNUNG),
        "defekt/pruefsumme_gestoert": gekipptes_bit(vorlage, -1),
        "defekt/nur_fuellbytes": bytes(len(vorlage)),
        "defekt/nur_endekennungen": bytes([ENDEKENNUNG]) * len(vorlage),
    }


def main() -> None:
    vorlage = telegramme_laden(AUFGEZEICHNET)[VORLAGE]
    telegramme_schreiben(SYNTHETISCH, alarmfaelle(vorlage) | messwertfaelle(vorlage) | defekte_faelle(vorlage))


if __name__ == "__main__":
    main()
