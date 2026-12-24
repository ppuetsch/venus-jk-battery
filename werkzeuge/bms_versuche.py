"""Stellt einem BMS Leseanfragen, während der alte Treiber es weiter jede Sekunde abfragt.

    python3 bms_versuche.py ttyUSB2 > versuche.jsonl

Gesendet wird nur in der Pause nach einer vollständigen regulären Antwort. Mitgelesen wird über
usbmon, dem alten Treiber gehen also keine Daten verloren. Vor jedem Versuch muss das BMS wieder
regulär geantwortet haben, sonst bricht das Skript ab.
"""

import json
import os
import sys
import time

import serial
from leseanfragen import feld_lesen, modbus_register_lesen
from usb_mitschnitt import Geraetenummer, busnummer, ereignisse_lesen, geraetenummer

from venus_jk_battery.telegramm import TelegrammUngueltigError, felder_lesen

type Versuche = dict[str, bytes]

WIEDERHOLUNGEN = 2
BAUDRATE = 115200
ABSTAND_LAUT_PROTOKOLL_SEKUNDEN = 0.1
ANTWORTZEIT_SEKUNDEN = 0.45
GEDULD_SEKUNDEN = 20.0

VERSUCHE: Versuche = {
    "nw_ladestand": feld_lesen(0x85),
    "nw_zellspannungen": feld_lesen(0x79),
    "nw_strom": feld_lesen(0x84),
    "nw_kaelteschutz_laden": feld_lesen(0xA5),
    "modbus_version": modbus_register_lesen(1, 0x1400, 16),
    "modbus_zellspannungen": modbus_register_lesen(1, 0x1200, 16),
    "modbus_messwerte": modbus_register_lesen(1, 0x128A, 16),
}


class Beobachter:
    def __init__(self, port: str) -> None:
        self._geraet: Geraetenummer = geraetenummer(port)
        self._usbmon = os.open(f"/dev/usbmon{busnummer(port)}", os.O_RDONLY)

    def regulaere_antwort_abwarten(self) -> None:
        antwort = b""
        for ereignis in ereignisse_lesen(self._usbmon, frozenset({self._geraet}), time.monotonic() + GEDULD_SEKUNDEN):
            if ereignis.ist_anfrage_an_bms():
                antwort = b""
            elif ereignis.ist_antwort_vom_bms():
                antwort += ereignis.daten
                if ist_vollstaendig(antwort):
                    return
        raise SystemExit("Abbruch: keine reguläre Antwort des BMS mehr")

    def antwort_sammeln(self, eigene_anfrage: bytes, dauer: float = ANTWORTZEIT_SEKUNDEN) -> bytes:
        """Endet vorzeitig, sobald der alte Treiber wieder fragt, damit sich nichts vermischt."""
        antwort = b""
        ende = time.monotonic() + dauer
        for ereignis in ereignisse_lesen(self._usbmon, frozenset({self._geraet}), ende):
            if ereignis.ist_anfrage_an_bms() and ereignis.daten != eigene_anfrage:
                break
            if ereignis.ist_antwort_vom_bms():
                antwort += ereignis.daten
        return antwort


def ist_vollstaendig(antwort: bytes) -> bool:
    try:
        felder_lesen(antwort)
    except TelegrammUngueltigError:
        return False
    return True


def versuch_durchfuehren(beobachter: Beobachter, schnittstelle: serial.Serial, anfrage: bytes) -> bytes:
    beobachter.regulaere_antwort_abwarten()
    time.sleep(ABSTAND_LAUT_PROTOKOLL_SEKUNDEN)
    schnittstelle.write(anfrage)
    return beobachter.antwort_sammeln(anfrage)


def main() -> None:
    port = sys.argv[1]
    beobachter = Beobachter(port)
    with serial.Serial(f"/dev/{port}", baudrate=BAUDRATE, timeout=0) as schnittstelle:
        for name, anfrage in VERSUCHE.items():
            for _ in range(WIEDERHOLUNGEN):
                antwort = versuch_durchfuehren(beobachter, schnittstelle, anfrage)
                print(json.dumps({"versuch": name, "anfrage": anfrage.hex(), "antwort": antwort.hex()}), flush=True)
        beobachter.regulaere_antwort_abwarten()
    print("Das BMS antwortet dem alten Treiber weiterhin regulär.", file=sys.stderr)


if __name__ == "__main__":
    main()
