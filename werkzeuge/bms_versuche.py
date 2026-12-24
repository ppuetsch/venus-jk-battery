"""Stellt einem BMS Leseanfragen, während der alte Treiber es weiter jede Sekunde abfragt.

    python3 bms_versuche.py ttyUSB2 dokumentiert > versuche.jsonl

Gesendet wird nur in der Pause nach einer vollständigen regulären Antwort. Mitgelesen wird über
usbmon, dem alten Treiber gehen also keine Daten verloren. Vor jedem Versuch muss das BMS wieder
regulär geantwortet haben, und zwar mit unveränderten Einstellungen, sonst bricht das Skript ab.
"""

import json
import os
import sys
import time

import serial
from leseanfragen import feld_lesen, modbus_register_lesen
from usb_mitschnitt import Geraetenummer, busnummer, ereignisse_lesen, geraetenummer

from venus_jk_battery.telegramm import Felder, TelegrammUngueltigError, felder_lesen

type Versuche = dict[str, bytes]

BAUDRATE = 115200
ABSTAND_LAUT_PROTOKOLL_SEKUNDEN = 0.1
ANTWORTZEIT_SEKUNDEN = 0.45
GEDULD_SEKUNDEN = 20.0

DOKUMENTIERT: Versuche = {
    "nw_ladestand": feld_lesen(0x85),
    "nw_zellspannungen": feld_lesen(0x79),
    "nw_strom": feld_lesen(0x84),
    "nw_kaelteschutz_laden": feld_lesen(0xA5),
    "modbus_version": modbus_register_lesen(1, 0x1400, 16),
    "modbus_zellspannungen": modbus_register_lesen(1, 0x1200, 16),
    "modbus_messwerte": modbus_register_lesen(1, 0x128A, 16),
}
UNDOKUMENTIERT: Versuche = {f"feld_{kennung:02x}": feld_lesen(kennung) for kennung in (0x88, 0x8D, *range(0xC1, 0x100))}
VERSUCHSREIHEN = {"dokumentiert": DOKUMENTIERT, "undokumentiert": UNDOKUMENTIERT}

EINSTELLUNGEN = range(0x8E, 0xB6)
"""Schutzgrenzen, Schalter, Kapazität und Kennungen. Ohne Schreibbefehl dürfen sie sich nie ändern."""


class Beobachter:
    def __init__(self, port: str) -> None:
        self._geraet: Geraetenummer = geraetenummer(port)
        self._usbmon = os.open(f"/dev/usbmon{busnummer(port)}", os.O_RDONLY)

    def regulaere_antwort_abwarten(self) -> bytes:
        """Wertet nur Anfragen ab jetzt aus, denn im Puffer können noch veraltete Telegramme liegen."""
        beginn = time.time()
        antwort = b""
        anfrage_ist_neu = False
        for ereignis in ereignisse_lesen(self._usbmon, frozenset({self._geraet}), time.monotonic() + GEDULD_SEKUNDEN):
            if ereignis.ist_anfrage_an_bms():
                antwort = b""
                anfrage_ist_neu = ereignis.zeit >= beginn
            elif ereignis.ist_antwort_vom_bms() and anfrage_ist_neu:
                antwort += ereignis.daten
                if ist_regulaer(antwort):
                    return antwort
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


def ist_regulaer(antwort: bytes) -> bool:
    """Quittungen und Einzelabfragen sind auch gültige Telegramme, enthalten aber nur ein Feld."""
    try:
        return felder_lesen(antwort).keys() >= set(EINSTELLUNGEN)
    except TelegrammUngueltigError:
        return False


def einstellungen(telegramm: bytes) -> Felder:
    return {kennung: wert for kennung, wert in felder_lesen(telegramm).items() if kennung in EINSTELLUNGEN}


def unveraenderte_einstellungen_abwarten(beobachter: Beobachter, anfangs: Felder) -> None:
    if einstellungen(beobachter.regulaere_antwort_abwarten()) != anfangs:
        raise SystemExit("Abbruch: Einstellungen des BMS haben sich geändert")


def versuche_durchfuehren(beobachter: Beobachter, schnittstelle: serial.Serial, versuche: Versuche) -> None:
    anfangs = einstellungen(beobachter.regulaere_antwort_abwarten())
    for name, anfrage in versuche.items():
        time.sleep(ABSTAND_LAUT_PROTOKOLL_SEKUNDEN)
        schnittstelle.write(anfrage)
        antwort = beobachter.antwort_sammeln(anfrage)
        print(json.dumps({"versuch": name, "anfrage": anfrage.hex(), "antwort": antwort.hex()}), flush=True)
        unveraenderte_einstellungen_abwarten(beobachter, anfangs)


def main() -> None:
    port, versuchsreihe = sys.argv[1:]
    with serial.Serial(f"/dev/{port}", baudrate=BAUDRATE, timeout=0) as schnittstelle:
        versuche_durchfuehren(Beobachter(port), schnittstelle, VERSUCHSREIHEN[versuchsreihe])
    print("Das BMS antwortet weiterhin regulär, die Einstellungen sind unverändert.", file=sys.stderr)


if __name__ == "__main__":
    main()
