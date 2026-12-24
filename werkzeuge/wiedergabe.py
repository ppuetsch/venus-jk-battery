"""Spielt einen Mitschnitt durch die Fachlogik und zeigt, was der neue Treiber gemeldet hätte.

Aufruf: PYTHONPATH=src python werkzeuge/wiedergabe.py <mitschnitt.jsonl> <kalibrierversuch.jsonl>
Der zweite Mitschnitt liefert Spannung und Strom des MultiPlus.
"""

import json
import sys
from bisect import bisect_right
from collections.abc import Iterator
from pathlib import Path

from venus_jk_battery.batterie import Batterie, Batteriestand
from venus_jk_battery.lage import Empfang, Victronwerte
from venus_jk_battery.messung import messung_lesen
from venus_jk_battery.packs import Pack, pack_erkennen

AUSGABE_ALLE_SEKUNDEN = 15

type Zeitpunkt = float
type Portname = str
type Zeile = dict[str, object]
type Victronverlauf = list[tuple[Zeitpunkt, Victronwerte]]


def zeilen(datei: Path) -> list[Zeile]:
    return [json.loads(zeile) for zeile in datei.read_text(encoding="utf-8").splitlines()]


def empfangene_messungen(datei: Path) -> Iterator[tuple[Portname, Empfang]]:
    """Der Mitschnitt enthält eine Antwort in mehreren Stücken, sie endet mit der nächsten Anfrage. Als Zeitpunkt
    zählt wie im Treiber die Anfrage, zu der sie gehört."""
    stuecke: dict[Portname, bytes] = {}
    angefragt: dict[Portname, Zeitpunkt] = {}
    for zeile in zeilen(datei):
        port, daten = str(zeile["port"]), bytes.fromhex(str(zeile["daten"]))
        if zeile["richtung"] == "antwort":
            stuecke[port] = stuecke.get(port, b"") + daten
            continue
        if port in angefragt and port in stuecke:
            for empfang in _empfang(stuecke[port], angefragt[port]):
                yield port, empfang
        stuecke.pop(port, None)
        angefragt[port] = float(str(zeile["zeit"]))


def _empfang(antwort: bytes, zeitpunkt: Zeitpunkt) -> Iterator[Empfang]:
    try:
        yield Empfang(messung_lesen(antwort), zeitpunkt)
    except ValueError as fehler:
        print(f"verworfen: {fehler}")


def victronverlauf(datei: Path) -> Victronverlauf:
    return [
        (
            float(str(zeile["zeit"])),
            Victronwerte(float(str(zeile["victron_spannung"])), float(str(zeile["victron_strom"]))),
        )
        for zeile in zeilen(datei)
    ]


def zum_zeitpunkt(verlauf: Victronverlauf, zeitpunkt: Zeitpunkt) -> Victronwerte:
    stelle = bisect_right([zeit for zeit, _ in verlauf], zeitpunkt)
    return verlauf[max(0, stelle - 1)][1]


def staende(messungen: Iterator[Empfang], verlauf: Victronverlauf) -> Iterator[Batteriestand]:
    batterie = Batterie()
    empfangene: dict[Pack, Empfang] = {}
    naechster_takt = 0.0
    for empfang in messungen:
        empfangene[pack_erkennen(empfang.messung)] = empfang
        if empfang.zeitpunkt >= naechster_takt:
            naechster_takt = empfang.zeitpunkt + 1
            victron = zum_zeitpunkt(verlauf, empfang.zeitpunkt)
            yield batterie.aktualisieren(empfang.zeitpunkt, empfangene, victron)


def ausgeben(stand: Batteriestand) -> None:
    packs = " ".join(
        f"{pack.kennung}={messung.strom:6.1f}{'' if messung.laden_frei else '*'}"
        for pack, messung in sorted(stand.lage.sichtbare.items(), key=lambda paar: paar[0].kennung)
    )
    print(
        f"{packs} | Victron {stand.lage.victron.strom:6.1f} A | meldet {stand.spannung} V {stand.strom:6.1f} A "
        f"{stand.ladestand:.1f} % | bis {stand.ladespannung:.2f} V, laden {stand.ladegrenze:.0f} A, "
        f"entladen {stand.entladegrenze:.0f} A {stand.alarme or ''}"
    )


def main() -> None:
    mitschnitt, kalibrierversuch = map(Path, sys.argv[1:])
    verlauf = victronverlauf(kalibrierversuch)
    messungen = (empfang for _, empfang in empfangene_messungen(mitschnitt))
    for nummer, stand in enumerate(staende(messungen, verlauf)):
        if nummer % AUSGABE_ALLE_SEKUNDEN == 0:
            ausgeben(stand)


if __name__ == "__main__":
    main()
