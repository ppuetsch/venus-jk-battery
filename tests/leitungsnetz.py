"""Rechnet die Kabelströme der Anlage aus den Packströmen.

Plus und Minus bilden je einen Ring: Sammelschiene, Pack 1, mittleres Pack, Pack 2, Sammelschiene. Die Klemmen
eines abgeschalteten Packs bleiben Teil des Rings.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from venus_jk_battery.messung import Ampere
from venus_jk_battery.packs import ALT_LF304, NEU_LF304, NEU_MB31, Pack

type Milliohm = float

KUPFER_MILLIOHM_MM2_JE_METER = 17.5
UEBERGANG_JE_KABEL: Milliohm = 0.2
"""Passt zu den an der Anlage gemessenen Widerständen."""


@dataclass(frozen=True)
class Kabel:
    querschnitt_mm2: float
    laenge_m: float
    hoechststrom: Ampere
    """Bei 30 °C Luft erreicht der Leiter damit rund 60 °C."""

    @property
    def widerstand(self) -> Milliohm:
        return KUPFER_MILLIOHM_MM2_JE_METER * self.laenge_m / self.querschnitt_mm2 + UEBERGANG_JE_KABEL


DUENNE_ZULEITUNG = Kabel(querschnitt_mm2=25, laenge_m=2, hoechststrom=120)
DICKE_ZULEITUNG = Kabel(querschnitt_mm2=50, laenge_m=1.5, hoechststrom=192)
PACKVERBINDER = Kabel(querschnitt_mm2=21.15, laenge_m=0.5, hoechststrom=110)

type Kabelstroeme = list[tuple[Kabel, Ampere]]


def kabelstroeme(packstroeme: Mapping[Pack, Ampere]) -> Kabelstroeme:
    plus = _ringstroeme(packstroeme, zu_pack_1=DUENNE_ZULEITUNG, zu_pack_2=DICKE_ZULEITUNG)
    minus = _ringstroeme(packstroeme, zu_pack_1=DICKE_ZULEITUNG, zu_pack_2=DUENNE_ZULEITUNG)
    return plus + minus


def _ringstroeme(packstroeme: Mapping[Pack, Ampere], zu_pack_1: Kabel, zu_pack_2: Kabel) -> Kabelstroeme:
    """Rund um den Ring heben sich die Spannungsabfälle auf. Daraus folgt, wie sich das mittlere Pack aufteilt."""
    pack_1, pack_2, mitte = (packstroeme[pack] for pack in (ALT_LF304, NEU_MB31, NEU_LF304))
    ringwiderstand = zu_pack_1.widerstand + zu_pack_2.widerstand + 2 * PACKVERBINDER.widerstand
    ueber_pack_1 = (
        PACKVERBINDER.widerstand * mitte + zu_pack_2.widerstand * (pack_2 + mitte) - zu_pack_1.widerstand * pack_1
    ) / ringwiderstand
    ueber_pack_2 = mitte - ueber_pack_1
    return [
        (PACKVERBINDER, ueber_pack_1),
        (PACKVERBINDER, ueber_pack_2),
        (zu_pack_1, pack_1 + ueber_pack_1),
        (zu_pack_2, pack_2 + ueber_pack_2),
    ]
