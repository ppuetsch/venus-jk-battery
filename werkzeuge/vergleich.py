"""Vergleicht den neuen Treiber mit dem abgelösten, während nur der abgelöste steuert.

Aufruf: PYTHONPATH=src python werkzeuge/vergleich.py <telegramme.jsonl> <alt.jsonl>
Die Telegramme stammen aus usb_mitschnitt.py, die Werte des abgelösten Treibers aus venus_werte.py, beide zur
gleichen Zeit aufgenommen. Beide Treiber sehen so dieselben Telegramme.
"""

import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from wiedergabe import Portname, Victronverlauf, Zeile, Zeitpunkt, empfangene_messungen, staende, zeilen

from venus_jk_battery.batterie import Batteriestand
from venus_jk_battery.lage import Empfang, Victronwerte
from venus_jk_battery.messung import Messung

type Pfad = str

ALTERSGRENZE_SEKUNDEN = 4
"""So alt darf das Telegramm sein, aus dem der abgelöste Treiber seinen gemeldeten Wert hat."""
TOLERANZ = 0.006
ANLAUFZEIT_SEKUNDEN = 120
"""Bis dahin steigen die Grenzen des neuen Treibers von null an und seine Messung der Stromanteile läuft."""
MASSGEBLICHE_INSTANZ = 1
"""Venus wendet nur die Grenzen dieses Packs an (BmsInstance)."""

VERGLEICHBARE_WERTE: dict[Pfad, Callable[[Messung], float]] = {
    "Dc/0/Voltage": lambda messung: messung.spannung,
    "Dc/0/Current": lambda messung: messung.strom,
    "Soc": lambda messung: messung.ladestand,
    "System/MinCellVoltage": lambda messung: messung.niedrigste_zelle,
    "System/MaxCellVoltage": lambda messung: messung.hoechste_zelle,
    "System/Temperature1": lambda messung: messung.zelltemperaturen[0],
    "System/Temperature2": lambda messung: messung.zelltemperaturen[1],
    "System/MOSTemperature": lambda messung: messung.temperatur_mosfet,
    "History/ChargeCycles": lambda messung: messung.ladezyklen,
    "Balancing": lambda messung: messung.balanciert,
}


@dataclass(frozen=True)
class Altmeldung:
    zeit: Zeitpunkt
    dienst: str
    werte: dict[Pfad, float | str | None]

    @classmethod
    def aus_zeile(cls, zeile: Zeile) -> "Altmeldung":
        werte = zeile["werte"]
        if not isinstance(werte, dict):
            raise TypeError(f"Werte erwartet, nicht {werte!r}")
        return cls(float(str(zeile["zeit"])), str(zeile["dienst"]), werte)

    def ist_vom_multiplus(self) -> bool:
        return ".vebus." in self.dienst

    def ist_massgeblich(self) -> bool:
        return self.werte.get("DeviceInstance") == MASSGEBLICHE_INSTANZ

    @property
    def port(self) -> Portname:
        return self.dienst.rsplit(".", 1)[-1]

    def zahl(self, pfad: Pfad) -> float | None:
        wert = self.werte.get(pfad)
        return wert if isinstance(wert, int | float) else None


def altmeldungen(datei: Path) -> list[Altmeldung]:
    return [Altmeldung.aus_zeile(zeile) for zeile in zeilen(datei) if "werte" in zeile]


def abweichungen_beim_dekodieren(
    empfangene: Iterable[tuple[Portname, Empfang]], meldungen: Iterable[Altmeldung]
) -> tuple[Counter[Pfad], dict[Pfad, list[str]]]:
    """Ein gemeldeter Wert stimmt, wenn er in einem der letzten Telegramme dieses Ports steht."""
    je_port: dict[Portname, list[Empfang]] = defaultdict(list)
    for port, empfang in empfangene:
        je_port[port].append(empfang)
    geprueft: Counter[Pfad] = Counter()
    abweichungen: dict[Pfad, list[str]] = defaultdict(list)
    for meldung in meldungen:
        juengste = [
            empfang.messung
            for empfang in je_port[meldung.port]
            if 0 <= meldung.zeit - empfang.zeitpunkt <= ALTERSGRENZE_SEKUNDEN
        ]
        for pfad, lesen in VERGLEICHBARE_WERTE.items() if juengste else ():
            alter_wert = meldung.zahl(pfad)
            geprueft[pfad] += 1
            if alter_wert is None or all(abs(lesen(messung) - alter_wert) > TOLERANZ for messung in juengste):
                abweichungen[pfad].append(f"{meldung.port}: alt {alter_wert}, neu {lesen(juengste[-1])}")
    return geprueft, abweichungen


def victronverlauf(meldungen: Iterable[Altmeldung]) -> Victronverlauf:
    return [
        (meldung.zeit, Victronwerte(meldung.zahl("Dc/0/Voltage"), meldung.zahl("Dc/0/Current")))
        for meldung in meldungen
        if meldung.ist_vom_multiplus()
    ]


def spanne(werte: Iterable[float | None], einheit: str) -> str:
    bekannte = [wert for wert in werte if wert is not None]
    if not bekannte:
        return "keine Werte"
    return f"{min(bekannte):8.2f} bis {max(bekannte):8.2f} {einheit}, Median {median(bekannte):8.2f}"


def dekodieren_ausgeben(geprueft: Counter[Pfad], abweichungen: dict[Pfad, list[str]]) -> None:
    print("Dekodieren: abweichende von geprüften Werten")
    for pfad, anzahl in geprueft.items():
        beispiele = "; ".join(abweichungen[pfad][:3])
        print(f"  {pfad:24} {len(abweichungen[pfad]):6} von {anzahl:6}  {beispiele}")


def batterie_ausgeben(neue: list[Batteriestand], alte: list[Altmeldung], victron: list[Altmeldung]) -> None:
    print("Ganze Batterie")
    print(f"  Ladegrenze neu        {spanne((stand.ladegrenze for stand in neue), 'A')}")
    print(f"  Ladegrenze alt        {spanne((meldung.zahl('Info/MaxChargeCurrent') for meldung in alte), 'A')}")
    print(f"  Entladegrenze neu     {spanne((stand.entladegrenze for stand in neue), 'A')}")
    print(f"  Entladegrenze alt     {spanne((meldung.zahl('Info/MaxDischargeCurrent') for meldung in alte), 'A')}")
    print(f"  Ladespannung neu      {spanne((stand.ladespannung for stand in neue), 'V')}")
    print(f"  Ladespannung alt      {spanne((meldung.zahl('Info/MaxChargeVoltage') for meldung in alte), 'V')}")
    print(f"  Ladestand neu         {spanne((stand.ladestand for stand in neue), '%')}")
    print(f"  Ladestand MultiPlus   {spanne((meldung.zahl('Soc') for meldung in victron), '%')}")
    print(f"  Strom Packs - Victron {spanne(map(stromunterschied, neue), 'A')}")
    print(f"  Spannung Victron-neu  {spanne(map(spannungsunterschied, neue), 'V')}")
    print(f"  Alarme neu            {dict(Counter(name for stand in neue for name in stand.alarme)) or 'keine'}")
    print(f"  Sekunden mit fehlendem Pack: {sum(not stand.lage.alle_antworten() for stand in neue)} von {len(neue)}")


def stromunterschied(stand: Batteriestand) -> float | None:
    strom = stand.lage.victron.strom
    return None if strom is None else stand.lage.sichtbarer_strom - strom


def spannungsunterschied(stand: Batteriestand) -> float | None:
    victron = stand.lage.victron.spannung
    return None if victron is None or stand.spannung is None else victron - stand.spannung


def main() -> None:
    telegramme, alt = map(Path, sys.argv[1:])
    empfangene = list(empfangene_messungen(telegramme))
    meldungen = altmeldungen(alt)
    batterien = [meldung for meldung in meldungen if not meldung.ist_vom_multiplus()]
    dekodieren_ausgeben(*abweichungen_beim_dekodieren(empfangene, batterien))
    alle = list(staende((empfang for _, empfang in empfangene), victronverlauf(meldungen)))
    neue = [stand for stand in alle if stand.lage.jetzt - alle[0].lage.jetzt >= ANLAUFZEIT_SEKUNDEN]
    massgebliche = [meldung for meldung in batterien if meldung.ist_massgeblich()]
    batterie_ausgeben(neue, massgebliche, [meldung for meldung in meldungen if meldung.ist_vom_multiplus()])


if __name__ == "__main__":
    main()
