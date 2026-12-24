"""Misst, wie oft ein BMS seinen Strommesswert erneuert, mit mehreren Einzelabfragen je Pause.

    python3 bms_takt.py ttyUSB2 > takt.jsonl

Der Abstand von 100 ms ist der kleinste, den das Protokoll erlaubt. Es gelten die Schutzregeln
aus bms_versuche.py.
"""

import json
import sys
import time

import serial
from bms_versuche import ABSTAND_LAUT_PROTOKOLL_SEKUNDEN, BAUDRATE, Beobachter
from leseanfragen import feld_lesen

STROM = 0x84
DURCHGAENGE = 25
ABFRAGEN_JE_PAUSE = 6


def pause_nutzen(beobachter: Beobachter, schnittstelle: serial.Serial, durchgang: int) -> None:
    anfrage = feld_lesen(STROM)
    beobachter.regulaere_antwort_abwarten()
    time.sleep(ABSTAND_LAUT_PROTOKOLL_SEKUNDEN)
    for _ in range(ABFRAGEN_JE_PAUSE):
        zeit = time.time()
        schnittstelle.write(anfrage)
        antwort = beobachter.antwort_sammeln(anfrage, ABSTAND_LAUT_PROTOKOLL_SEKUNDEN)
        print(json.dumps({"durchgang": durchgang, "zeit": zeit, "antwort": antwort.hex()}), flush=True)


def main() -> None:
    port = sys.argv[1]
    beobachter = Beobachter(port)
    with serial.Serial(f"/dev/{port}", baudrate=BAUDRATE, timeout=0) as schnittstelle:
        for durchgang in range(DURCHGAENGE):
            pause_nutzen(beobachter, schnittstelle, durchgang)
        beobachter.regulaere_antwort_abwarten()
    print("Das BMS antwortet dem alten Treiber weiterhin regulär.", file=sys.stderr)


if __name__ == "__main__":
    main()
