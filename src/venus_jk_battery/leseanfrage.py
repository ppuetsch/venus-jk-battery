"""Die eine Anfrage, die der Treiber an ein BMS stellt. Er liest nur und schreibt nie."""

from venus_jk_battery.telegramm import ENDEKENNUNG, STARTKENNUNG, Feldkennung, pruefsumme

ALLES_LESEN = 0x06
QUELLE_RECHNER = 0x03
ANFRAGE = 0x00
ALLE_FELDER: Feldkennung = 0x00


def nw_anfrage(befehl: int, kennung: Feldkennung) -> bytes:
    rumpf = bytes(4) + bytes([befehl, QUELLE_RECHNER, ANFRAGE, kennung]) + bytes(4) + bytes([ENDEKENNUNG])
    laenge = 2 + len(rumpf) + 4
    inhalt = STARTKENNUNG + laenge.to_bytes(2, "big") + rumpf
    return inhalt + pruefsumme(inhalt)


def alles_lesen() -> bytes:
    return nw_anfrage(ALLES_LESEN, ALLE_FELDER)
