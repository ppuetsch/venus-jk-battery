"""Übersetzt die Felder eines Telegramms in Messwerte mit Einheiten."""

from collections.abc import Iterator
from dataclasses import dataclass

from venus_jk_battery.telegramm import ZELLSPANNUNGEN, Felder, Feldkennung, felder_lesen

type Volt = float
type Ampere = float
type Grad = int
type Prozent = float
type Alarmname = str
type Alarmstufe = int
type Alarme = dict[Alarmname, Alarmstufe]

ZELLENZAHL = 16
BYTES_JE_ZELLE = 3

TEMPERATUR_MOSFET: Feldkennung = 0x80
TEMPERATUR_1: Feldkennung = 0x81
TEMPERATUR_2: Feldkennung = 0x82
SPANNUNG: Feldkennung = 0x83
STROM: Feldkennung = 0x84
LADESTAND: Feldkennung = 0x85
LADEZYKLEN: Feldkennung = 0x87
ALARME: Feldkennung = 0x8B
SCHALTZUSTAND: Feldkennung = 0x8C
KAPAZITAET: Feldkennung = 0xAA
HERSTELLDATUM: Feldkennung = 0xB5
VERSION: Feldkennung = 0xB7
BENOETIGTE_FELDER = frozenset(
    {
        ZELLSPANNUNGEN,
        TEMPERATUR_MOSFET,
        TEMPERATUR_1,
        TEMPERATUR_2,
        SPANNUNG,
        STROM,
        LADESTAND,
        LADEZYKLEN,
        ALARME,
        SCHALTZUSTAND,
        KAPAZITAET,
        HERSTELLDATUM,
        VERSION,
    }
)

LADERICHTUNG = 0x8000
HOECHSTE_POSITIVE_TEMPERATUR = 100

WARNUNG: Alarmstufe = 1
ALARM: Alarmstufe = 2

ALARMBITS: dict[int, tuple[Alarmname, Alarmstufe]] = {
    0: ("LowSoc", ALARM),
    1: ("HighInternalTemperature", ALARM),
    2: ("HighVoltage", ALARM),
    3: ("LowVoltage", ALARM),
    5: ("HighChargeCurrent", WARNUNG),
    6: ("HighDischargeCurrent", WARNUNG),
    7: ("CellImbalance", WARNUNG),
    10: ("HighCellVoltage", WARNUNG),
    11: ("LowCellVoltage", WARNUNG),
    12: ("InternalFailure", WARNUNG),
    13: ("InternalFailure", WARNUNG),
}
"""Namen wie unter /Alarms bei Victron. Die Stufen stammen vom abgelösten Treiber, Bit 12 und 13 (Schutzchip)
hat er ignoriert."""

HITZE_BITS = (4, 8)
KAELTE_BIT = 9

ZELLSPANNUNG_MIN: Volt = 1.0
ZELLSPANNUNG_MAX: Volt = 5.0
LADESTAND_MAX: Prozent = 100


class MessungUnplausibelError(ValueError):
    """Das Telegramm ist formal gültig, seine Werte können aber nicht stimmen."""


@dataclass(frozen=True)
class Messung:
    zellspannungen: tuple[Volt, ...]
    temperatur_mosfet: Grad
    zelltemperaturen: tuple[Grad, Grad]
    spannung: Volt
    strom: Ampere
    ladestand: Prozent
    ladezyklen: int
    kapazitaet: int
    laden_frei: bool
    entladen_frei: bool
    balanciert: bool
    alarme: Alarme
    herstelldatum: str
    version: str

    @property
    def hoechste_zelle(self) -> Volt:
        return max(self.zellspannungen)

    @property
    def niedrigste_zelle(self) -> Volt:
        return min(self.zellspannungen)

    @property
    def mittlere_zelle(self) -> Volt:
        return sum(self.zellspannungen) / len(self.zellspannungen)


def messung_lesen(telegramm: bytes) -> Messung:
    """Unplausible Werte verwerfen das ganze Telegramm. Das Pack gilt dann nach kurzer Zeit als stumm, und
    dafür gibt es vorsichtige Regeln. Einzelne alte Werte weiterzuverwenden wäre dagegen unsichtbar."""
    felder = felder_lesen(telegramm)
    if fehlend := BENOETIGTE_FELDER - felder.keys():
        raise MessungUnplausibelError(f"Felder fehlen: {', '.join(f'0x{kennung:02x}' for kennung in sorted(fehlend))}")
    messung = _aus_feldern(felder)
    _plausibilitaet_pruefen(messung)
    return messung


def _aus_feldern(felder: Felder) -> Messung:
    strom = _strom(_zahl(felder[STROM]))
    schalter = _zahl(felder[SCHALTZUSTAND])
    return Messung(
        zellspannungen=tuple(_zellspannungen(felder[ZELLSPANNUNGEN][1:])),
        temperatur_mosfet=_temperatur(_zahl(felder[TEMPERATUR_MOSFET])),
        zelltemperaturen=(_temperatur(_zahl(felder[TEMPERATUR_1])), _temperatur(_zahl(felder[TEMPERATUR_2]))),
        spannung=_zahl(felder[SPANNUNG]) / 100,
        strom=strom,
        ladestand=_zahl(felder[LADESTAND]),
        ladezyklen=_zahl(felder[LADEZYKLEN]),
        kapazitaet=_zahl(felder[KAPAZITAET]),
        laden_frei=_bit_gesetzt(schalter, 0),
        entladen_frei=_bit_gesetzt(schalter, 1),
        balanciert=_bit_gesetzt(schalter, 2),
        alarme=_alarme(_zahl(felder[ALARME]), laedt=strom > 0),
        herstelldatum=_text(felder[HERSTELLDATUM]),
        version=_text(felder[VERSION]).replace("_", " ").strip(),
    )


def _zahl(wert: bytes) -> int:
    return int.from_bytes(wert, "big")


def _text(wert: bytes) -> str:
    return wert.decode("ascii", errors="replace").strip("\x00 ")


def _bit_gesetzt(wert: int, bit: int) -> bool:
    return bool(wert >> bit & 1)


def _zellspannungen(eintraege: bytes) -> Iterator[Volt]:
    """Je Zelle eine Nummer und die Spannung in Millivolt."""
    for position in range(0, len(eintraege), BYTES_JE_ZELLE):
        yield _zahl(eintraege[position + 1 : position + BYTES_JE_ZELLE]) / 1000


def _temperatur(rohwert: int) -> Grad:
    """Das Protokoll überträgt −1 °C als 101 und −40 °C als 140."""
    return rohwert if rohwert <= HOECHSTE_POSITIVE_TEMPERATUR else HOECHSTE_POSITIVE_TEMPERATUR - rohwert


def _strom(rohwert: int) -> Ampere:
    """Positiv ist Laden, wie bei Victron."""
    betrag = (rohwert & ~LADERICHTUNG) / 100
    return betrag if rohwert & LADERICHTUNG else 0.0 - betrag


def _alarme(bits: int, *, laedt: bool) -> Alarme:
    """Victron trennt Temperaturalarme beim Laden von allen übrigen, das BMS tut das nicht."""
    alarme = {name: stufe for bit, (name, stufe) in ALARMBITS.items() if _bit_gesetzt(bits, bit)}
    if any(_bit_gesetzt(bits, bit) for bit in HITZE_BITS):
        alarme["HighChargeTemperature" if laedt else "HighTemperature"] = WARNUNG
    if _bit_gesetzt(bits, KAELTE_BIT):
        alarme["LowChargeTemperature" if laedt else "LowTemperature"] = WARNUNG
    return alarme


def _plausibilitaet_pruefen(messung: Messung) -> None:
    if len(messung.zellspannungen) != ZELLENZAHL:
        raise MessungUnplausibelError(f"{len(messung.zellspannungen)} Zellen")
    if messung.niedrigste_zelle < ZELLSPANNUNG_MIN or messung.hoechste_zelle > ZELLSPANNUNG_MAX:
        raise MessungUnplausibelError(f"Zellspannungen {messung.niedrigste_zelle} bis {messung.hoechste_zelle} V")
    if messung.ladestand > LADESTAND_MAX:
        raise MessungUnplausibelError(f"Ladestand {messung.ladestand} %")
