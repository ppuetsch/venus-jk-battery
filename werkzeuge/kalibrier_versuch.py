"""Misst Packströme und Victron-Strom beim Laden, erst mit allen Packs, dann reihum ohne eines.

    python3 kalibrier_versuch.py --board 192.0.2.1 ttyUSB2=aa:bb:.. ttyUSB1=aa:bb:.. > messung.jsonl

Läuft auf der Venus. Getrennt wird über die Firmware aus ble_empfaenger, geladen über den
Netz-Sollwert bei erzwungener Absorption. Sollwert, Float und Packs stellt das Skript in jedem Fall
wieder her. Ein Pack, das Venus als steuerndes BMS nutzt, darf nicht getrennt werden, weil dessen
Ladesperre das Laden aller Packs beendet.
"""

import argparse
import http.client
import json
import signal
import sys
import time
from collections.abc import Callable
from types import FrameType

import dbus

type Port = str
type BleAdresse = str
type Messwert = float | None

PACKS: tuple[Port, ...] = ("ttyUSB1", "ttyUSB2", "ttyUSB3")
MULTIPLUS = "com.victronenergy.vebus.ttyUSB0"
VENUS_EINSTELLUNGEN = "com.victronenergy.settings"
NETZ_SOLLWERT = "/Settings/CGwacs/AcPowerSetPoint"
LADEPHASE_VORGEBEN = "/VebusSetChargeState"
ABSORPTION_ERZWINGEN = 2
FLOAT_ERZWINGEN = 3

LADELEISTUNG_WATT = 4500.0
EINSCHWINGZEIT_SEKUNDEN = 40
MESSZEIT_SEKUNDEN = 120
STROMARM_AMPERE = 20.0
GEDULD_SEKUNDEN = 45
FUNKZEIT_SEKUNDEN = 100
ZUSCHALTVERSUCHE = 5

PACKSTROM_MAX_AMPERE = 110.0
ZELLSPANNUNG_MAX_VOLT = 3.46


class VersuchsabbruchError(RuntimeError):
    """Eine Grenze wurde verletzt oder ein Schaltvorgang nicht bestätigt."""


class Venus:
    def __init__(self) -> None:
        self._bus = dbus.SystemBus()

    def lesen(self, dienst: str, pfad: str) -> Messwert:
        try:
            wert = self._bus.get_object(dienst, pfad, introspect=False).GetValue()
            return float(wert)
        except (dbus.DBusException, TypeError, ValueError):
            return None

    def netz_sollwert_setzen(self, watt: float) -> None:
        self._setzen(VENUS_EINSTELLUNGEN, NETZ_SOLLWERT, dbus.Double(watt, variant_level=1))

    def ladephase_vorgeben(self, phase: int) -> None:
        self._setzen(MULTIPLUS, LADEPHASE_VORGEBEN, dbus.Int32(phase, variant_level=1))

    def packwert(self, port: Port, pfad: str) -> Messwert:
        return self.lesen(f"com.victronenergy.battery.{port}", pfad)

    def _setzen(self, dienst: str, pfad: str, wert: object) -> None:
        self._bus.get_object(dienst, pfad, introspect=False).SetValue(wert)


class Schaltboard:
    def __init__(self, rechner: str) -> None:
        self._rechner = rechner

    def trennen(self, adresse: BleAdresse) -> None:
        self._aufrufen("trennen", adresse)

    def zuschalten(self, adresse: BleAdresse) -> None:
        self._aufrufen("zuschalten", adresse)

    def _aufrufen(self, aktion: str, adresse: BleAdresse) -> None:
        verbindung = http.client.HTTPConnection(self._rechner, timeout=FUNKZEIT_SEKUNDEN)
        try:
            verbindung.request("POST", f"/{aktion}?adresse={adresse}", body=b"")
            status = verbindung.getresponse().status
            melden(f"Board: {aktion}, HTTP {status}")
        except (OSError, http.client.HTTPException) as fehler:
            melden(f"Board: {aktion} gescheitert, {fehler}")
        finally:
            verbindung.close()


def melden(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {text}", file=sys.stderr, flush=True)


def abwarten(bedingung: Callable[[], bool], geduld: float = GEDULD_SEKUNDEN) -> bool:
    ende = time.monotonic() + geduld
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(1)
    return False


def ist_getrennt(venus: Venus, port: Port) -> bool:
    return [venus.packwert(port, pfad) for pfad in ("/Io/AllowToCharge", "/Io/AllowToDischarge")] == [0, 0]


def ist_verbunden(venus: Venus, port: Port) -> bool:
    return [venus.packwert(port, pfad) for pfad in ("/Io/AllowToCharge", "/Io/AllowToDischarge")] == [1, 1]


def ist_stromarm(venus: Venus) -> bool:
    strom = venus.lesen(MULTIPLUS, "/Dc/0/Current")
    return strom is not None and abs(strom) < STROMARM_AMPERE


def grenzen_pruefen(venus: Venus) -> None:
    for port in PACKS:
        strom, zellspannung = venus.packwert(port, "/Dc/0/Current"), venus.packwert(port, "/System/MaxCellVoltage")
        if strom is None or zellspannung is None:
            raise VersuchsabbruchError(f"{port} liefert keine Werte")
        if abs(strom) > PACKSTROM_MAX_AMPERE or zellspannung > ZELLSPANNUNG_MAX_VOLT:
            raise VersuchsabbruchError(f"{port}: {strom} A, höchste Zelle {zellspannung} V")


def messwert_ausgeben(venus: Venus, lage: str, eingeschwungen: bool) -> None:
    zeile = {
        "zeit": time.time(),
        "lage": lage,
        "eingeschwungen": eingeschwungen,
        "victron_strom": venus.lesen(MULTIPLUS, "/Dc/0/Current"),
        "victron_spannung": venus.lesen(MULTIPLUS, "/Dc/0/Voltage"),
        "ladephase": venus.lesen(MULTIPLUS, "/VebusChargeState"),
        "packstroeme": {port: venus.packwert(port, "/Dc/0/Current") for port in PACKS},
        "packspannungen": {port: venus.packwert(port, "/Dc/0/Voltage") for port in PACKS},
    }
    print(json.dumps(zeile), flush=True)


def laden_und_messen(venus: Venus, lage: str) -> None:
    melden(f"Laden, {lage}")
    venus.netz_sollwert_setzen(LADELEISTUNG_WATT)
    beginn = time.monotonic()
    while (vergangen := time.monotonic() - beginn) < EINSCHWINGZEIT_SEKUNDEN + MESSZEIT_SEKUNDEN:
        grenzen_pruefen(venus)
        messwert_ausgeben(venus, lage, vergangen >= EINSCHWINGZEIT_SEKUNDEN)
        time.sleep(1)


def stromarm_machen(venus: Venus, sollwert: float) -> None:
    venus.netz_sollwert_setzen(sollwert)
    if not abwarten(lambda: ist_stromarm(venus)):
        melden("Strom sinkt nicht unter die Grenze, es wird trotzdem geschaltet")


def sicher_zuschalten(venus: Venus, board: Schaltboard, port: Port, adresse: BleAdresse) -> None:
    for _ in range(ZUSCHALTVERSUCHE):
        board.zuschalten(adresse)
        if abwarten(lambda: ist_verbunden(venus, port), geduld=10):
            melden(f"{port} ist wieder verbunden")
            return
    raise VersuchsabbruchError(f"{port} ließ sich nicht zuschalten, das Board versucht es nach acht Minuten selbst")


def ohne_pack_messen(venus: Venus, board: Schaltboard, port: Port, adresse: BleAdresse, sollwert: float) -> None:
    stromarm_machen(venus, sollwert)
    try:
        board.trennen(adresse)
        if not abwarten(lambda: ist_getrennt(venus, port), geduld=10):
            raise VersuchsabbruchError(f"{port} hat sich nicht getrennt")
        melden(f"{port} ist getrennt")
        laden_und_messen(venus, f"ohne {port}")
    finally:
        stromarm_machen(venus, sollwert)
        sicher_zuschalten(venus, board, port, adresse)


def abbruchsignal(_signal: int, _rahmen: FrameType | None) -> None:
    raise VersuchsabbruchError("von außen beendet")


def pack_mit_adresse(text: str) -> tuple[Port, BleAdresse]:
    port, adresse = text.split("=")
    return port, adresse


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--board", required=True)
    parser.add_argument("packs", nargs="+", type=pack_mit_adresse, help="Port=BLE-Adresse")
    parameter = parser.parse_args()
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, abbruchsignal)
    venus, board = Venus(), Schaltboard(parameter.board)
    sollwert = venus.lesen(VENUS_EINSTELLUNGEN, NETZ_SOLLWERT)
    if sollwert is None or not all(ist_verbunden(venus, port) for port in PACKS):
        raise SystemExit("Abbruch: Ausgangslage unklar, es wurde nichts geändert")
    try:
        venus.ladephase_vorgeben(ABSORPTION_ERZWINGEN)
        laden_und_messen(venus, "alle Packs")
        for port, adresse in parameter.packs:
            ohne_pack_messen(venus, board, port, adresse, sollwert)
    finally:
        venus.netz_sollwert_setzen(sollwert)
        venus.ladephase_vorgeben(FLOAT_ERZWINGEN)
        melden("Sollwert und Float wiederhergestellt")


if __name__ == "__main__":
    main()
