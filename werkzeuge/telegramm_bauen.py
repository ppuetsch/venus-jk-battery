"""Baut Telegramme für Tests: echte Vorlage, einzelne Felder ersetzt, Länge und Prüfsumme neu gerechnet."""

from venus_jk_battery.telegramm import (
    FUSS_BYTES,
    KOPF_BYTES,
    PRUEFSUMME_BYTES,
    STARTKENNUNG,
    Felder,
    felder_lesen,
    pruefsumme,
)

POSITION_TERMINALNUMMER = 4


def mit_ersetzten_feldern(vorlage: bytes, ersatz: Felder) -> bytes:
    felder = felder_lesen(vorlage) | ersatz
    nutzdaten = b"".join(bytes([kennung]) + wert for kennung, wert in felder.items())
    kopfrest = vorlage[POSITION_TERMINALNUMMER:KOPF_BYTES]
    fuss = vorlage[-FUSS_BYTES:-PRUEFSUMME_BYTES]
    laenge = 2 + len(kopfrest) + len(nutzdaten) + FUSS_BYTES
    inhalt = STARTKENNUNG + laenge.to_bytes(2, "big") + kopfrest + nutzdaten + fuss
    return inhalt + pruefsumme(inhalt)
