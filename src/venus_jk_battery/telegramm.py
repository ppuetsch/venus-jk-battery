"""Rahmen, Prüfsumme und Feldaufteilung der Antwort eines JK-BMS auf „alle Daten lesen“.

Aufbau: 11 Byte Kopf (Startkennung, Länge, Terminalnummer, Befehl, Quelle, Art), danach die Felder
aus je einer Kennung und ihrem Wert, zuletzt 9 Byte Fuß (Satznummer, Endekennung, Prüfsumme).
"""

type Feldkennung = int
type Felder = dict[Feldkennung, bytes]

STARTKENNUNG = b"\x4e\x57"
ENDEKENNUNG = 0x68
KOPF_BYTES = 11
FUSS_BYTES = 9
PRUEFSUMME_BYTES = 4
POSITION_ENDEKENNUNG = -(PRUEFSUMME_BYTES + 1)

ZELLSPANNUNGEN = 0x79
FELDLAENGEN: dict[Feldkennung, int] = {
    **dict.fromkeys((0x85, 0x86, 0x9D, 0xA9, 0xAB, 0xAC, 0xAE, 0xAF, 0xB1, 0xB3, 0xB8, 0xC0), 1),
    **dict.fromkeys((0x80, 0x81, 0x82, 0x83, 0x84, 0x87, 0x8A, 0x8B, 0x8C, 0xAD, 0xB0), 2),
    **dict.fromkeys(range(0x8E, 0x9D), 2),
    **dict.fromkeys(range(0x9E, 0xA9), 2),
    **dict.fromkeys((0x89, 0xAA, 0xB5, 0xB6, 0xB9), 4),
    0xB2: 10,
    0xB4: 8,
    0xB7: 15,
    0xBA: 24,
}


class TelegrammUngueltigError(ValueError):
    """Das Telegramm ist abgeschnitten, gestört oder enthält unbekannte Felder."""


def pruefsumme(inhalt: bytes) -> bytes:
    """Die BMS addieren alle Bytes und senden nur die unteren 16 Bit, die oberen beiden Bytes bleiben 0."""
    return (sum(inhalt) & 0xFFFF).to_bytes(PRUEFSUMME_BYTES, "big")


def rahmen_pruefen(telegramm: bytes) -> None:
    if len(telegramm) < KOPF_BYTES + FUSS_BYTES:
        raise TelegrammUngueltigError(f"nur {len(telegramm)} Byte")
    if not telegramm.startswith(STARTKENNUNG):
        raise TelegrammUngueltigError("Startkennung fehlt")
    if int.from_bytes(telegramm[2:4], "big") != len(telegramm) - len(STARTKENNUNG):
        raise TelegrammUngueltigError("Längenangabe passt nicht")
    if telegramm[POSITION_ENDEKENNUNG] != ENDEKENNUNG:
        raise TelegrammUngueltigError("Endekennung fehlt")
    if telegramm[-PRUEFSUMME_BYTES:] != pruefsumme(telegramm[:-PRUEFSUMME_BYTES]):
        raise TelegrammUngueltigError("Prüfsumme falsch")


def felder_lesen(telegramm: bytes) -> Felder:
    rahmen_pruefen(telegramm)
    return _felder_zerlegen(telegramm[KOPF_BYTES:-FUSS_BYTES])


def _felder_zerlegen(nutzdaten: bytes) -> Felder:
    felder: Felder = {}
    position = 0
    while position < len(nutzdaten):
        kennung = nutzdaten[position]
        ende = position + 1 + _wertlaenge(nutzdaten, position)
        if ende > len(nutzdaten):
            raise TelegrammUngueltigError(f"Feld 0x{kennung:02x} ist abgeschnitten")
        felder[kennung] = nutzdaten[position + 1 : ende]
        position = ende
    return felder


def _wertlaenge(nutzdaten: bytes, position: int) -> int:
    """Nur das Feld der Zellspannungen hat eine veränderliche Länge, sie steht in seinem ersten Byte."""
    kennung = nutzdaten[position]
    if kennung == ZELLSPANNUNGEN and position + 1 < len(nutzdaten):
        return 1 + nutzdaten[position + 1]
    if kennung not in FELDLAENGEN:
        raise TelegrammUngueltigError(f"unbekanntes Feld 0x{kennung:02x}")
    return FELDLAENGEN[kennung]
