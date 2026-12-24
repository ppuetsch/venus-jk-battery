"""Macht aus Mitschnitten von usb_mitschnitt.py Testfälle, die ins öffentliche Repo dürfen.

    python werkzeuge/aufzeichnung_anonymisieren.py entladen=aufzeichnungen/entladen.jsonl

Der Name vor dem Gleichheitszeichen beschreibt die Lage der Anlage und wird Teil der Fallnamen.
Gestörte Telegramme werden nur gezählt, weil sich ihre privaten Felder nicht sicher finden lassen.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from telegramm_bauen import mit_ersetzten_feldern
from testfaelle import AUFGEZEICHNET, Telegramme, telegramme_schreiben

from venus_jk_battery.telegramm import Felder, TelegrammUngueltigError, felder_lesen

FAELLE_JE_PACK_UND_LAGE = 12

BETRIEBSMINUTEN = 0xB6
PRIVATE_FELDER: Felder = {
    0xB2: b"0000".ljust(10, b"\x00"),  # Passwort für Parameteränderungen
    0xB4: b"Input Us",  # Nutzerfeld, Werkseinstellung
    BETRIEBSMINUTEN: (1_000_000).to_bytes(4, "big"),
    0xBA: b"Input Userdata".ljust(24, b"\x00"),  # Nutzerfeld mit angehängter Seriennummer
}

HERSTELLDATUM = 0xB5
KAPAZITAET = 0xAA
PACKNAMEN = {(b"22", 304): "alt_lf304", (b"24", 304): "neu_lf304", (b"24", 310): "neu_mb31"}


def antworten_je_port(mitschnitt: Path) -> dict[str, list[bytes]]:
    """Eine Antwort besteht aus allen Paketen zwischen zwei Anfragen. Die erste und die letzte je Port
    können abgeschnitten sein, weil der Mitschnitt mitten im Betrieb beginnt und endet."""
    antworten: dict[str, list[bytes]] = defaultdict(lambda: [b""])
    for zeile in map(json.loads, mitschnitt.read_text(encoding="utf-8").splitlines()):
        if zeile["richtung"] == "anfrage":
            antworten[zeile["port"]].append(b"")
        else:
            antworten[zeile["port"]][-1] += bytes.fromhex(zeile["daten"])
    return {port: liste[1:-1] for port, liste in antworten.items()}


def ist_gueltig(telegramm: bytes) -> bool:
    try:
        felder_lesen(telegramm)
    except TelegrammUngueltigError:
        return False
    return True


def packname(telegramm: bytes) -> str:
    felder = felder_lesen(telegramm)
    return PACKNAMEN[felder[HERSTELLDATUM][:2], int.from_bytes(felder[KAPAZITAET], "big")]


def gleichmaessige_auswahl(telegramme: list[bytes]) -> list[bytes]:
    schrittweite = max(1, len(telegramme) // FAELLE_JE_PACK_UND_LAGE)
    return telegramme[::schrittweite][:FAELLE_JE_PACK_UND_LAGE]


def faelle_aus_mitschnitt(lage: str, mitschnitt: Path) -> Telegramme:
    faelle: Telegramme = {}
    for port, antworten in antworten_je_port(mitschnitt).items():
        gueltige = [antwort for antwort in antworten if ist_gueltig(antwort)]
        print(f"{lage}, {port}: {len(gueltige)} gültig, {len(antworten) - len(gueltige)} gestört")
        for nummer, telegramm in enumerate(gleichmaessige_auswahl(gueltige), start=1):
            faelle[f"{packname(telegramm)}/{lage}/{nummer:02}"] = mit_ersetzten_feldern(telegramm, PRIVATE_FELDER)
    return faelle


def main() -> None:
    faelle: Telegramme = {}
    for argument in sys.argv[1:]:
        lage, pfad = argument.split("=", maxsplit=1)
        faelle |= faelle_aus_mitschnitt(lage, Path(pfad))
    telegramme_schreiben(AUFGEZEICHNET, faelle)


if __name__ == "__main__":
    main()
