"""Startet den echten Treiber an simulierten Anschlüssen und einem eigenen D-Bus.

Braucht Linux, dbus-python, PyGObject und velib_python von Victron, siehe Dockerfile.
"""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from simuliertes_bms import SimuliertesBms
from testfaelle import AUFGEZEICHNET, telegramme_laden

dbus = pytest.importorskip("dbus")
pytest.importorskip("vedbus")

DIENST = "com.victronenergy.battery.jkpacks"
MULTIPLUS = "com.victronenergy.vebus.attrappe"
FAELLE = {
    "AltLf304": "alt_lf304/entladen/01",
    "NeuMb31": "neu_mb31/entladen/01",
    "NeuLf304": "neu_lf304/entladen/01",
}
FRIST_SEKUNDEN = 15
FRIST_BEI_HAENGENDEM_BUS_SEKUNDEN = 25
SPANNUNG_AM_MULTIPLUS = 53.4

type Packkennung = str
type Prozess = subprocess.Popen[bytes]


@dataclass
class Anlage:
    bms: dict[Packkennung, SimuliertesBms]
    multiplus: Prozess = field(init=False)
    treiber: Prozess = field(init=False)

    def __post_init__(self) -> None:
        self.multiplus = subprocess.Popen(  # noqa: S603
            [sys.executable, str(Path(__file__).with_name("multiplus_attrappe.py"))]
        )
        self.treiber_starten()

    def treiber_starten(self) -> None:
        anschluesse = [str(eines.pfad) for eines in self.bms.values()]
        self.treiber = subprocess.Popen([sys.executable, "-m", "venus_jk_battery", *anschluesse])  # noqa: S603
        warten_bis(lambda: wert("/System/NrOfModulesOnline") == len(self.bms))

    def beenden(self) -> None:
        for prozess in (self.treiber, self.multiplus):
            prozess.kill()
            prozess.wait()


@pytest.fixture
def anlage(tmp_path: Path) -> Iterator[Anlage]:
    telegramme = telegramme_laden(AUFGEZEICHNET)
    laufende = Anlage({pack: SimuliertesBms(tmp_path / pack, telegramme[fall]) for pack, fall in FAELLE.items()})
    yield laufende
    laufende.beenden()


def aufrufen(dienst: str, pfad: str, methode: str, *argumente: object) -> object:
    """Der Test läuft weiter, auch wenn er seinen Bus absichtlich beendet hat."""
    bus = dbus.SessionBus()
    bus.set_exit_on_disconnect(False)
    return bus.call_blocking(dienst, pfad, None, methode, None, argumente)


def wert(pfad: str) -> object:
    """None, solange der Dienst fehlt oder den Wert nicht kennt."""
    try:
        gelesen = aufrufen(DIENST, pfad, "GetValue")
    except dbus.DBusException:
        return None
    return None if isinstance(gelesen, dbus.Array) else gelesen


def strom_am_multiplus_setzen(ampere: float) -> None:
    aufrufen(MULTIPLUS, "/Dc/0/Current", "SetValue", dbus.Double(ampere, variant_level=1))


def busprozess() -> int:
    name = "org.freedesktop.DBus"
    return int(str(aufrufen(name, "/org/freedesktop/DBus", "GetConnectionUnixProcessID", name)))


def warten_bis(bedingung: Callable[[], bool]) -> None:
    ende = time.monotonic() + FRIST_SEKUNDEN
    while not bedingung():
        assert time.monotonic() < ende, "Zustand nicht rechtzeitig erreicht"
        time.sleep(0.2)


def warten_auf_zustand(pack: Packkennung, zustand: str) -> None:
    warten_bis(lambda: wert(f"/Packs/{pack}/State") == zustand)


@pytest.mark.usefixtures("anlage")
def test_drei_packs_erscheinen_als_eine_batterie() -> None:
    assert wert("/DeviceInstance") == 1
    assert wert("/Connected") == 1
    assert wert("/Dc/0/Voltage") == pytest.approx(53.1, abs=0.1)
    assert wert("/Packs/AltLf304/Soc") == 89
    assert wert("/Alarms/BmsCable") == 0


def test_verstummtes_pack_kommt_zurueck(anlage: Anlage) -> None:
    anlage.bms["NeuMb31"].antwortet = False
    warten_auf_zustand("NeuMb31", "silent")
    assert wert("/Alarms/BmsCable") == 1
    assert wert("/Dc/0/Voltage") == SPANNUNG_AM_MULTIPLUS

    anlage.bms["NeuMb31"].antwortet = True
    warten_auf_zustand("NeuMb31", "online")
    assert wert("/Alarms/BmsCable") == 0


def test_zwei_abgezogene_datenstecker_halten_die_anlage_nicht_an(anlage: Anlage) -> None:
    strom_am_multiplus_setzen(-60)
    anlage.bms["NeuMb31"].antwortet = anlage.bms["NeuLf304"].antwortet = False

    warten_auf_zustand("NeuMb31", "silent")
    warten_auf_zustand("NeuLf304", "silent")

    assert wert("/Dc/0/Current") == -60
    assert wert("/Info/MaxDischargeCurrent") == pytest.approx(100 / 0.8)
    assert wert("/Info/MaxChargeCurrent") == pytest.approx(100 / 0.8 / 2)


def test_abgezogener_usb_adapter_wird_nach_dem_anstecken_wieder_benutzt(anlage: Anlage) -> None:
    anlage.bms["AltLf304"].abziehen()
    warten_auf_zustand("AltLf304", "silent")
    assert anlage.treiber.poll() is None

    anlage.bms["AltLf304"].anstecken()
    warten_auf_zustand("AltLf304", "online")


def test_vertauschte_adapter_aendern_die_zuordnung_nicht(anlage: Anlage) -> None:
    altes, mb31 = anlage.bms["AltLf304"], anlage.bms["NeuMb31"]
    altes.antwortet = mb31.antwortet = False
    warten_auf_zustand("AltLf304", "silent")
    altes.antwort, mb31.antwort = mb31.antwort, altes.antwort
    altes.antwortet = mb31.antwortet = True

    warten_auf_zustand("AltLf304", "online")
    warten_auf_zustand("NeuMb31", "online")
    assert wert("/Packs/AltLf304/Soc") == 89


@pytest.mark.parametrize("stoerung", ["abgeschnitten", "gekipptes Bit", "Rauschen", "zu spät"])
def test_unbrauchbare_antworten_zaehlen_wie_keine(anlage: Anlage, stoerung: str) -> None:
    for eines in anlage.bms.values():
        if stoerung == "zu spät":
            eines.verzoegerung_sekunden = 0.8
        else:
            eines.antwort = gestoert(eines.antwort, stoerung)

    warten_bis(lambda: wert("/Alarms/BmsCable") == 2)

    assert wert("/Info/MaxChargeCurrent") == 0
    assert wert("/Soc") is not None


def gestoert(antwort: bytes, stoerung: str) -> bytes:
    if stoerung == "abgeschnitten":
        return antwort[:100]
    if stoerung == "gekipptes Bit":
        return antwort[:50] + bytes([antwort[50] ^ 1]) + antwort[51:]
    return bytes(byte ^ 0x5A for byte in antwort)


def test_verschwundener_multiplus_dienst_haelt_die_batterie_nicht_auf(anlage: Anlage) -> None:
    anlage.multiplus.kill()
    anlage.bms["NeuMb31"].antwortet = False

    warten_auf_zustand("NeuMb31", "silent")

    assert wert("/Dc/0/Voltage") == pytest.approx(53.1, abs=0.1)


def test_beendeter_treiber_verschwindet_vom_bus_und_kommt_nach_neustart_zurueck(anlage: Anlage) -> None:
    """Venus sieht zwischendurch keine Batterie mehr statt eingefrorener Werte."""
    anlage.treiber.kill()
    anlage.treiber.wait()
    warten_bis(lambda: wert("/Connected") is None)

    anlage.treiber_starten()

    assert wert("/DeviceInstance") == 1


@pytest.mark.parametrize("ausfall", [signal.SIGKILL, signal.SIGSTOP], ids=["beendet", "hängt"])
def test_ohne_bus_beendet_sich_der_treiber(anlage: Anlage, ausfall: signal.Signals) -> None:
    """Der Dienstverwalter von Venus startet ihn dann neu."""
    bus = busprozess()
    os.kill(bus, ausfall)
    try:
        assert anlage.treiber.wait(FRIST_BEI_HAENGENDEM_BUS_SEKUNDEN) != 0
    finally:
        if ausfall is signal.SIGSTOP:
            os.kill(bus, signal.SIGCONT)
