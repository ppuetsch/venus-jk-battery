"""Startet den echten Treiber an simulierten Anschlüssen und einem eigenen D-Bus.

Braucht Linux, dbus-python, PyGObject und velib_python von Victron im PYTHONPATH:
dbus-run-session -- python3 -m pytest tests/integration
"""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Thread

import pytest
from testfaelle import AUFGEZEICHNET, telegramme_laden

from venus_jk_battery.leseanfrage import alles_lesen

dbus = pytest.importorskip("dbus")
pytest.importorskip("vedbus")

DIENST = "com.victronenergy.battery.jkpacks"
FAELLE = ("alt_lf304/entladen/01", "neu_mb31/entladen/01", "neu_lf304/entladen/01")
FRIST_SEKUNDEN = 15


class SimuliertesBms:
    def __init__(self, antwort: bytes) -> None:
        self._steuerseite, geraeteseite = os.openpty()
        self.pfad = os.ttyname(geraeteseite)
        self.antwort = antwort
        self.antwortet = True
        Thread(target=self._bedienen, daemon=True).start()

    def _bedienen(self) -> None:
        eingang = b""
        while True:
            eingang += os.read(self._steuerseite, 1024)
            if eingang.endswith(alles_lesen()):
                eingang = b""
                if self.antwortet:
                    os.write(self._steuerseite, self.antwort)


@pytest.fixture
def bms() -> list[SimuliertesBms]:
    telegramme = telegramme_laden(AUFGEZEICHNET)
    return [SimuliertesBms(telegramme[fall]) for fall in FAELLE]


@pytest.fixture
def treiber(bms: list[SimuliertesBms]) -> Iterator[subprocess.Popen[bytes]]:
    attrappe = Path(__file__).with_name("multiplus_attrappe.py")
    multiplus = subprocess.Popen([sys.executable, str(attrappe)])  # noqa: S603
    prozess = subprocess.Popen([sys.executable, "-m", "venus_jk_battery", *(eines.pfad for eines in bms)])  # noqa: S603
    warten_bis(lambda: wert("/System/NrOfModulesOnline") == len(FAELLE))
    yield prozess
    for laufender in (prozess, multiplus):
        laufender.kill()
        laufender.wait()


def wert(pfad: str) -> object:
    """None, solange der Dienst fehlt oder den Wert nicht kennt."""
    try:
        gelesen = dbus.SessionBus().call_blocking(DIENST, pfad, None, "GetValue", "", [])
    except dbus.DBusException:
        return None
    return None if isinstance(gelesen, dbus.Array) else gelesen


def warten_bis(bedingung: Callable[[], bool]) -> None:
    ende = time.monotonic() + FRIST_SEKUNDEN
    while not bedingung():
        assert time.monotonic() < ende, "Zustand nicht rechtzeitig erreicht"
        time.sleep(0.2)


@pytest.mark.usefixtures("treiber")
def test_drei_packs_erscheinen_als_eine_batterie() -> None:
    assert wert("/DeviceInstance") == 1
    assert wert("/Connected") == 1
    assert wert("/Dc/0/Voltage") == pytest.approx(53.1, abs=0.1)
    assert wert("/Packs/AltLf304/Soc") == 89
    assert wert("/Alarms/BmsCable") == 0


@pytest.mark.usefixtures("treiber")
def test_verstummtes_pack_kommt_zurueck(bms: list[SimuliertesBms]) -> None:
    bms[1].antwortet = False
    warten_bis(lambda: wert("/Packs/NeuMb31/State") == "silent")
    assert wert("/Alarms/BmsCable") == 1
    assert wert("/Dc/0/Voltage") == 53.4

    bms[1].antwortet = True
    warten_bis(lambda: wert("/Packs/NeuMb31/State") == "online")
    assert wert("/Alarms/BmsCable") == 0


@pytest.mark.usefixtures("treiber")
def test_abgeschnittene_antworten_zaehlen_wie_keine(bms: list[SimuliertesBms]) -> None:
    for eines in bms:
        eines.antwort = eines.antwort[:100]

    warten_bis(lambda: wert("/Alarms/BmsCable") == 2)

    assert wert("/Info/MaxChargeCurrent") == 0
    assert wert("/Soc") is not None


def test_beendeter_treiber_verschwindet_vom_bus(treiber: subprocess.Popen[bytes]) -> None:
    """Venus sieht dann keine Batterie mehr statt eingefrorener Werte."""
    assert treiber.poll() is None

    treiber.kill()

    warten_bis(lambda: wert("/Connected") is None)
