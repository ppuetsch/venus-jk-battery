"""Hält fest, wie der abgelöste Treiber dbus-serialbattery die Testtelegramme dekodiert (Golden Master).

    python werkzeuge/referenz_erzeugen.py ../dbus-serialbattery/dbus-serialbattery

Bekannte Dekodierfehler des alten Treibers stehen in korrekturen() und ersetzen dessen Werte.
"""

import importlib
import logging
import sys
from itertools import chain
from pathlib import Path
from typing import Any

from testfaelle import AUFGEZEICHNET, REFERENZ, SYNTHETISCH, Fallname, telegramme_laden, zeilen_schreiben

type Werte = dict[str, object]

ALARMNAMEN = (
    "high_voltage",
    "high_cell_voltage",
    "low_voltage",
    "low_cell_voltage",
    "low_soc",
    "high_charge_current",
    "high_discharge_current",
    "cell_imbalance",
    "high_charge_temperature",
    "low_charge_temperature",
    "high_temperature",
    "low_temperature",
    "high_internal_temperature",
)


def korrekturen() -> dict[Fallname, Werte]:
    """Negative Temperaturen beginnen erst bei 101, der alte Treiber rechnet schon ab 99 um. Ist im
    Schaltzustand Bit 3 gesetzt („battery down“), liest er alle Schalter um eine Stelle versetzt."""
    schaltzustaende: dict[Fallname, Werte] = {
        f"schaltzustand/{bits:04b}": {
            "laden_frei": bool(bits & 0b001),
            "entladen_frei": bool(bits & 0b010),
            "balanciert": bool(bits & 0b100),
        }
        for bits in range(0b1000, 0b10000)
    }
    return {"temperatur/99": {"temperatur_1": 99}, "temperatur/100": {"temperatur_1": 100}, **schaltzustaende}


class AlterTreiber:
    def __init__(self, verzeichnis: Path) -> None:
        sys.path.insert(0, str(verzeichnis))
        self._modul: Any = importlib.import_module("bms.jkbms")
        logging.getLogger("SerialBattery").setLevel(logging.CRITICAL)

    def dekodieren(self, telegramm: bytes) -> Werte | None:
        """None bedeutet: Der alte Treiber hat das Telegramm verworfen oder ist daran gescheitert."""
        batterie = self._batterie_mit_antwort(telegramm)
        try:
            gelesen = batterie.refresh_data() and batterie.get_settings() and batterie.refresh_data()
        except Exception as fehler:
            print(f"alter Treiber scheitert: {fehler!r}", file=sys.stderr)
            return None
        return werte_der_batterie(batterie) if gelesen else None

    def _batterie_mit_antwort(self, telegramm: bytes) -> Any:
        self._modul.read_serial_data = lambda *_, **__: bytearray(telegramm)
        batterie = self._modul.Jkbms("aufzeichnung", 115200, None)
        batterie.update_ha_max_charge_current = lambda: None
        batterie.update_is_pv_battery_discharge_enabled = lambda: None
        return batterie


def werte_der_batterie(batterie: Any) -> Werte:
    return {
        "zellspannungen": [zelle.voltage for zelle in batterie.cells],
        "temperatur_mosfet": batterie.temperature_mos,
        "temperatur_1": batterie.temperature_1,
        "temperatur_2": batterie.temperature_2,
        "spannung": batterie.voltage,
        "strom": batterie.current + 0.0,
        "ladestand": batterie.soc,
        "ladezyklen": batterie.history.charge_cycles,
        "kapazitaet": batterie.capacity,
        "laden_frei": batterie.charge_fet,
        "entladen_frei": batterie.discharge_fet,
        "balanciert": batterie.balancing,
        "alarme": {name: getattr(batterie.protection, name) for name in ALARMNAMEN},
        "version": batterie.version,
        "pack": batterie.unique_identifier(),
    }


def referenzzeile(fall: Fallname, werte: Werte | None, korrektur: Werte) -> dict[str, object]:
    """Unter „alter_treiber“ bleibt sichtbar, welche Werte korrigiert wurden."""
    if werte is None:
        return {"fall": fall, "werte": None}
    falsche_werte = {name: werte[name] for name, richtig in korrektur.items() if werte[name] != richtig}
    zeile: dict[str, object] = {"fall": fall, "werte": werte | korrektur}
    return zeile | {"alter_treiber": falsche_werte} if falsche_werte else zeile


def main() -> None:
    alter_treiber = AlterTreiber(Path(sys.argv[1]).resolve())
    bekannte_korrekturen = korrekturen()
    faelle = chain(telegramme_laden(AUFGEZEICHNET).items(), telegramme_laden(SYNTHETISCH).items())
    zeilen_schreiben(
        REFERENZ,
        (
            referenzzeile(fall, alter_treiber.dekodieren(telegramm), bekannte_korrekturen.get(fall, {}))
            for fall, telegramm in faelle
        ),
    )


if __name__ == "__main__":
    main()
