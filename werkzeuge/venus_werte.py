"""Schreibt mit, was der abgelöste Treiber und der MultiPlus auf dem D-Bus melden. Liest nur.

Läuft ohne Installation auf dem GX-Gerät:

    ssh root@venus 'nice -n 19 python3 - --dauer 60' < venus_werte.py > alt.jsonl
"""

import argparse
import json
import time

import dbus

PRAEFIX_BATTERIE = "com.victronenergy.battery."
PRAEFIX_MULTIPLUS = "com.victronenergy.vebus."
TAKT_SEKUNDEN = 1.0
BATTERIEN_JEDEN_WIEVIELTEN_TAKT = 5
"""Eine Batterie meldet rund 300 Werte. Öfter gefragt, bremste das den laufenden Treiber."""

type Werte = dict[str, float | str | None]


def dienste(bus: dbus.SystemBus, praefix: str) -> list[str]:
    return [str(name) for name in bus.list_names() if name.startswith(praefix)]


def lesen(bus: dbus.SystemBus, dienst: str, pfad: str) -> object:
    return bus.call_blocking(dienst, pfad, None, "GetValue", "", [], timeout=2)


def als_wert(gelesen: object) -> float | str | None:
    """Venus meldet Unbekanntes als leere Liste."""
    if isinstance(gelesen, int | float):
        return float(gelesen)
    return str(gelesen) if isinstance(gelesen, str) else None


def batteriewerte(bus: dbus.SystemBus, dienst: str) -> Werte:
    gelesen = lesen(bus, dienst, "/")
    return {str(pfad): als_wert(wert) for pfad, wert in gelesen.items()} if isinstance(gelesen, dict) else {}


def multipluswerte(bus: dbus.SystemBus, dienst: str) -> Werte:
    return {pfad: als_wert(lesen(bus, dienst, f"/{pfad}")) for pfad in ("Dc/0/Voltage", "Dc/0/Current", "Soc")}


def ausgeben(dienst: str, werte: Werte) -> None:
    print(json.dumps({"zeit": time.time(), "dienst": dienst, "werte": werte}), flush=True)


def takt(bus: dbus.SystemBus, *, mit_batterien: bool) -> None:
    for dienst in dienste(bus, PRAEFIX_MULTIPLUS):
        ausgeben(dienst, multipluswerte(bus, dienst))
    for dienst in dienste(bus, PRAEFIX_BATTERIE) if mit_batterien else []:
        ausgeben(dienst, batteriewerte(bus, dienst))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dauer", type=float, required=True, help="Sekunden bis zum selbsttätigen Ende")
    ende = time.monotonic() + parser.parse_args().dauer
    bus = dbus.SystemBus()
    nummer = 0
    while time.monotonic() < ende:
        try:
            takt(bus, mit_batterien=nummer % BATTERIEN_JEDEN_WIEVIELTEN_TAKT == 0)
        except dbus.DBusException as fehler:
            print(json.dumps({"zeit": time.time(), "fehler": str(fehler)}), flush=True)
        nummer += 1
        time.sleep(TAKT_SEKUNDEN)


if __name__ == "__main__":
    main()
