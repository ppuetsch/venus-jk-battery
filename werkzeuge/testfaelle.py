"""Ablage der Telegramme und Referenzwerte unter tests/daten, je Zeile ein Fall als JSON."""

import json
from collections.abc import Iterable
from pathlib import Path

type Fallname = str
type Telegramme = dict[Fallname, bytes]

DATENVERZEICHNIS = Path(__file__).resolve().parent.parent / "tests" / "daten"
AUFGEZEICHNET = DATENVERZEICHNIS / "aufgezeichnet.jsonl"
SYNTHETISCH = DATENVERZEICHNIS / "synthetisch.jsonl"
REFERENZ = DATENVERZEICHNIS / "referenz.jsonl"


def zeilen_schreiben(ziel: Path, zeilen: Iterable[dict[str, object]]) -> None:
    text = "".join(json.dumps(zeile, ensure_ascii=False) + "\n" for zeile in zeilen)
    ziel.write_text(text, encoding="utf-8", newline="\n")


def telegramme_schreiben(ziel: Path, telegramme: Telegramme) -> None:
    zeilen_schreiben(ziel, ({"fall": fall, "telegramm": daten.hex()} for fall, daten in telegramme.items()))


def telegramme_laden(quelle: Path) -> Telegramme:
    zeilen = map(json.loads, quelle.read_text(encoding="utf-8").splitlines())
    return {zeile["fall"]: bytes.fromhex(zeile["telegramm"]) for zeile in zeilen}
