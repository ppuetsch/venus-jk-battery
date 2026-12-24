"""Liest den Verkehr der BMS-Adapter passiv über usbmon mit, während ein anderer Treiber sie benutzt.

Der laufende Treiber wird weder angehalten noch neu gestartet, und es geht nichts an die BMS. Das
Skript braucht nur die Standardbibliothek und muss nicht installiert werden:

    ssh root@venus 'nice -n 19 python3 - --dauer 60 ttyUSB1 ttyUSB2' < usb_mitschnitt.py > roh.jsonl

Auf demselben Bus hängt beim Raspberry Pi auch die Netzwerkkarte. Verkehr fremder Geräte wird
deshalb sofort verworfen und nie ausgegeben.
"""

import argparse
import fcntl
import json
import os
import select
import struct
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

type Geraetenummer = int
type Portname = str

EREIGNISKOPF = struct.Struct("<QBBBBHbbqiiII8s")
"""struct mon_bin_hdr aus Documentation/usb/usbmon.rst, 48 Byte wie von read() geliefert."""

STATISTIK = struct.Struct("<II")
IOCTL_STATISTIK_LESEN = 0x80089203
IOCTL_PUFFERGROESSE_SETZEN = 0x9204
PUFFERGROESSE_BYTES = 1024 * 1024
GROESSTES_EREIGNIS_BYTES = 256 * 1024
POSITION_GERAETENUMMER = 11

UEBERTRAGUNG_BULK = 3
RICHTUNG_ZUM_RECHNER = 0x80
EREIGNIS_ABGESCHICKT = ord("S")
EREIGNIS_ABGESCHLOSSEN = ord("C")

WARTEZEIT_SEKUNDEN = 1.0


@dataclass(frozen=True)
class UsbEreignis:
    art: int
    uebertragungsart: int
    endpunkt: int
    geraet: Geraetenummer
    zeit: float
    daten: bytes

    @classmethod
    def aus_rohdaten(cls, rohdaten: bytes) -> "UsbEreignis":
        kopf = EREIGNISKOPF.unpack_from(rohdaten)
        _, art, uebertragungsart, endpunkt, geraet, _, _, _, sekunden, mikrosekunden, _, _, laenge, _ = kopf
        daten = rohdaten[EREIGNISKOPF.size : EREIGNISKOPF.size + laenge]
        return cls(art, uebertragungsart, endpunkt, geraet, sekunden + mikrosekunden / 1e6, daten)

    def ist_anfrage_an_bms(self) -> bool:
        return self._ist_bulk_mit_daten() and self.art == EREIGNIS_ABGESCHICKT and not self._geht_zum_rechner()

    def ist_antwort_vom_bms(self) -> bool:
        return self._ist_bulk_mit_daten() and self.art == EREIGNIS_ABGESCHLOSSEN and self._geht_zum_rechner()

    def _ist_bulk_mit_daten(self) -> bool:
        return self.uebertragungsart == UEBERTRAGUNG_BULK and len(self.daten) > 0

    def _geht_zum_rechner(self) -> bool:
        return bool(self.endpunkt & RICHTUNG_ZUM_RECHNER)


def usb_geraet_des_ports(port: Portname) -> Path:
    """Steigt vom seriellen Port im sysfs auf bis zum USB-Gerät, das Bus und Gerätenummer kennt."""
    pfad = Path(f"/sys/class/tty/{port}/device").resolve(strict=True)
    return next(kandidat for kandidat in pfad.parents if (kandidat / "devnum").exists())


def busnummer(port: Portname) -> int:
    return int((usb_geraet_des_ports(port) / "busnum").read_text())


def geraetenummer(port: Portname) -> Geraetenummer:
    return int((usb_geraet_des_ports(port) / "devnum").read_text())


def gemeinsamer_bus(ports: list[Portname]) -> int:
    busse = {busnummer(port) for port in ports}
    if len(busse) != 1:
        raise SystemExit(f"Die Ports liegen auf verschiedenen USB-Bussen: {busse}")
    return busse.pop()


def ereignisse_lesen(usbmon: int, geraete: frozenset[Geraetenummer], ende: float) -> Iterator[UsbEreignis]:
    """Fremde Geräte fallen vor dem Dekodieren heraus, das spart auf dem Raspberry Pi viel Rechenzeit."""
    while (restzeit := ende - time.monotonic()) > 0:
        lesbar, _, _ = select.select([usbmon], [], [], min(restzeit, WARTEZEIT_SEKUNDEN))
        if lesbar:
            rohdaten = os.read(usbmon, GROESSTES_EREIGNIS_BYTES)
            if rohdaten[POSITION_GERAETENUMMER] in geraete:
                yield UsbEreignis.aus_rohdaten(rohdaten)


def als_zeile(ereignis: UsbEreignis, port: Portname) -> str:
    richtung = "anfrage" if ereignis.ist_anfrage_an_bms() else "antwort"
    return json.dumps({"zeit": ereignis.zeit, "port": port, "richtung": richtung, "daten": ereignis.daten.hex()})


def mitschreiben(usbmon: int, ports: list[Portname], ende: float) -> None:
    port_je_geraet = {geraetenummer(port): port for port in ports}
    for ereignis in ereignisse_lesen(usbmon, frozenset(port_je_geraet), ende):
        if ereignis.ist_anfrage_an_bms() or ereignis.ist_antwort_vom_bms():
            print(als_zeile(ereignis, port_je_geraet[ereignis.geraet]), flush=True)


def verlorene_ereignisse(usbmon: int) -> int:
    antwort = fcntl.ioctl(usbmon, IOCTL_STATISTIK_LESEN, bytes(STATISTIK.size))
    _, verloren = STATISTIK.unpack(antwort)
    return int(verloren)


def aufwand_melden(usbmon: int, dauer: float) -> None:
    rechenzeit = sum(os.times()[:2])
    print(
        f"verlorene Ereignisse: {verlorene_ereignisse(usbmon)}, CPU-Last: {100 * rechenzeit / dauer:.1f} %",
        file=sys.stderr,
    )


def aufrufparameter() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ports", nargs="+", help="Portnamen ohne /dev/, z. B. ttyUSB1")
    parser.add_argument("--dauer", type=float, required=True, help="Sekunden bis zum selbsttätigen Ende")
    return parser.parse_args()


def main() -> None:
    parameter = aufrufparameter()
    usbmon = os.open(f"/dev/usbmon{gemeinsamer_bus(parameter.ports)}", os.O_RDONLY)
    try:
        fcntl.ioctl(usbmon, IOCTL_PUFFERGROESSE_SETZEN, PUFFERGROESSE_BYTES)
        mitschreiben(usbmon, parameter.ports, time.monotonic() + parameter.dauer)
        aufwand_melden(usbmon, parameter.dauer)
    finally:
        os.close(usbmon)


if __name__ == "__main__":
    main()
