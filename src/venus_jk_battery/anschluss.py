"""Fragt die BMS über ihre USB-Adapter ab, je Anschluss in einem eigenen Thread."""

import logging
from threading import Lock, Thread
from time import monotonic, sleep

import serial

from venus_jk_battery.glaettung import Sekunden
from venus_jk_battery.lage import Empfang
from venus_jk_battery.leseanfrage import alles_lesen
from venus_jk_battery.messung import Messung, messung_lesen
from venus_jk_battery.packs import Pack, pack_erkennen
from venus_jk_battery.telegramm import STARTKENNUNG

type Geraetepfad = str

BAUDRATE = 115200
ANTWORTFRIST: Sekunden = 0.5
ABFRAGEABSTAND: Sekunden = 1
"""Neue Strommesswerte gibt es nur etwa alle 0,7 s."""
PAUSE_NACH_FEHLER: Sekunden = 2
LAENGE_DES_ANFANGS = len(STARTKENNUNG) + 2

protokoll = logging.getLogger(__name__)


class Postfach:
    """Übergibt die jeweils neueste Messung je Pack an den Hauptthread."""

    def __init__(self) -> None:
        self._sperre = Lock()
        self._empfangene: dict[Pack, Empfang] = {}

    def ablegen(self, messung: Messung, zeitpunkt: Sekunden) -> None:
        pack = pack_erkennen(messung)
        with self._sperre:
            self._empfangene[pack] = Empfang(messung, zeitpunkt)

    def abholen(self) -> dict[Pack, Empfang]:
        with self._sperre:
            return dict(self._empfangene)


def abfrage_starten(pfad: Geraetepfad, postfach: Postfach) -> None:
    """Ein Thread je Anschluss, damit ein hängender Adapter die übrigen nicht aufhält."""
    Thread(target=_dauerhaft_abfragen, args=(pfad, postfach), name=pfad, daemon=True).start()


def _dauerhaft_abfragen(pfad: Geraetepfad, postfach: Postfach) -> None:
    while True:
        try:
            _bis_zum_fehler_abfragen(pfad, postfach)
        except OSError as fehler:
            protokoll.warning("%s nicht verfügbar: %s", pfad, fehler)
        sleep(PAUSE_NACH_FEHLER)


def _bis_zum_fehler_abfragen(pfad: Geraetepfad, postfach: Postfach) -> None:
    with serial.Serial(pfad, BAUDRATE, timeout=ANTWORTFRIST, write_timeout=ANTWORTFRIST, exclusive=True) as port:
        while True:
            einmal_abfragen(port, postfach)
            sleep(ABFRAGEABSTAND)


def einmal_abfragen(port: serial.Serial, postfach: Postfach) -> None:
    """Der Zeitpunkt gilt ab der Anfrage, damit eine verzögerte Antwort nicht frischer wirkt, als sie ist."""
    zeitpunkt = monotonic()
    _verspaetete_antwort_verwerfen(port)
    port.write(alles_lesen())
    antwort = _antwort_lesen(port)
    try:
        postfach.ablegen(messung_lesen(antwort), zeitpunkt)
    except ValueError as fehler:
        protokoll.warning("%s: Antwort verworfen: %s", port.port, fehler)


def _verspaetete_antwort_verwerfen(port: serial.Serial) -> None:
    """reset_input_buffer() wirft bei abgezogenem Adapter termios.error, und das ist kein OSError."""
    port.read(port.in_waiting)


def _antwort_lesen(port: serial.Serial) -> bytes:
    anfang = port.read(LAENGE_DES_ANFANGS)
    if len(anfang) < LAENGE_DES_ANFANGS or not anfang.startswith(STARTKENNUNG):
        return anfang
    laenge_ohne_startkennung = int.from_bytes(anfang[len(STARTKENNUNG) :], "big")
    fehlende_bytes = max(0, laenge_ohne_startkennung - (LAENGE_DES_ANFANGS - len(STARTKENNUNG)))
    return anfang + port.read(fehlende_bytes)
