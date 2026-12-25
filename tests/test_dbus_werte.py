from dataclasses import replace

from bausteine import ALT_LF304, NEU_LF304, NEU_MB31, PACKS, RUHIG, Anlage, lage

from venus_jk_battery.batterie import Batteriestand
from venus_jk_battery.dbus_werte import ALARMNAMEN, dbus_werte


def test_pfade_bleiben_bei_jedem_ausfall_gleich() -> None:
    anlage = Anlage()
    gesund = dbus_werte(anlage.laufen(1))
    anlage.stumm = {NEU_MB31}
    eines_stumm = dbus_werte(anlage.laufen(10))
    anlage.stumm = set(PACKS)
    alle_stumm = dbus_werte(anlage.laufen(10))

    assert list(gesund) == list(eines_stumm) == list(alle_stumm)


def test_werte_fuer_venus() -> None:
    anlage = Anlage()
    anlage.strom(-90)

    werte = dbus_werte(anlage.laufen(1))

    assert werte["/Dc/0/Current"] == -90
    assert werte["/Dc/0/Power"] == -4781
    assert werte["/ConsumedAmphours"] == -461
    assert werte["/Info/MaxChargeVoltage"] == 55.2
    assert werte["/System/NrOfModulesOnline"] == 3
    assert werte["/System/MinVoltageCellId"] == "AltLf304 1"
    assert werte["/Packs/NeuMb31/Current"] == -30


def test_stummes_pack_zeigt_keine_alten_werte() -> None:
    anlage = Anlage()
    anlage.laufen(1)
    anlage.stumm = {NEU_MB31}

    werte = dbus_werte(anlage.laufen(10))

    assert werte["/Packs/NeuMb31/State"] == "silent"
    assert werte["/Packs/AltLf304/State"] == "online"
    packwerte = [wert for pfad, wert in werte.items() if pfad.startswith("/Packs/NeuMb31/")]
    assert packwerte == ["silent"] + [None] * (len(packwerte) - 1)
    assert werte["/System/NrOfModulesOffline"] == 1
    assert werte["/Alarms/BmsCable"] == 1


def test_ohne_jede_antwort_sind_messwerte_unbekannt() -> None:
    anlage = Anlage()
    anlage.laufen(1)
    anlage.victron_erreichbar = False
    anlage.stumm = set(PACKS)

    werte = dbus_werte(anlage.laufen(10))

    assert werte["/Dc/0/Voltage"] is None
    assert werte["/Dc/0/Power"] is None
    assert werte["/System/MaxCellVoltage"] is None
    assert werte["/Info/MaxChargeCurrent"] == 0
    assert werte["/Io/AllowToCharge"] == 0


def test_saemtliche_pfade_und_werte() -> None:
    """Venus und Home Assistant lesen genau diese Namen. Ein Tippfehler fiele sonst erst an der Anlage auf."""
    altes = replace(
        RUHIG,
        zellspannungen=(3.301, *(3.32,) * 14, 3.354),
        zelltemperaturen=(17, 18),
        strom=-20.5,
        ladestand=61,
        entladen_frei=False,
        balanciert=True,
        alarme={"LowSoc": 2},
    )
    neues = replace(RUHIG, zelltemperaturen=(19, 21), laden_frei=False, ladezyklen=7, spannung=53.2)
    stand = Batteriestand(
        lage=lage({ALT_LF304: altes, NEU_LF304: neues}, getrennte=[NEU_MB31]),
        spannung=53.204,
        strom=-20.496,
        ladestand=60.04,
        kapazitaet_ah=608,
        ladespannung=55.121,
        ladegrenze=100.04,
        entladegrenze=0,
        alarme={"LowSoc": 2, "BmsCable": 1},
    )

    werte = dbus_werte(stand)

    ohne_alarme = {pfad: wert for pfad, wert in werte.items() if "Alarms" not in pfad}
    assert ohne_alarme == {
        "/Dc/0/Voltage": 53.2,
        "/Dc/0/Current": -20.5,
        "/Dc/0/Power": -1090,
        "/Dc/0/Temperature": 18.8,
        "/Soc": 60.0,
        "/InstalledCapacity": 608,
        "/ConsumedAmphours": -243.0,
        "/Balancing": 1,
        "/Info/MaxChargeVoltage": 55.12,
        "/Info/BatteryLowVoltage": 49.6,
        "/Info/MaxChargeCurrent": 100.0,
        "/Info/MaxDischargeCurrent": 0,
        "/Io/AllowToCharge": 1,
        "/Io/AllowToDischarge": 0,
        "/System/NrOfCellsPerBattery": 16,
        "/System/NrOfModulesOnline": 2,
        "/System/NrOfModulesOffline": 1,
        "/System/NrOfModulesBlockingCharge": 1,
        "/System/NrOfModulesBlockingDischarge": 1,
        "/System/MinCellVoltage": 3.301,
        "/System/MinVoltageCellId": "AltLf304 1",
        "/System/MaxCellVoltage": 3.354,
        "/System/MaxVoltageCellId": "AltLf304 16",
        "/System/MinCellTemperature": 17,
        "/System/MinTemperatureCellId": "AltLf304 T1",
        "/System/MaxCellTemperature": 21,
        "/System/MaxTemperatureCellId": "NeuLf304 T2",
        **packpfade("AltLf304", "online", (100, 53.12, -20.5, 61, 100, 22, 17, 18, 1, 0, 1), altes.zellspannungen),
        **packpfade("NeuLf304", "online", (0, 53.2, 0, 50, 7, 22, 19, 21, 0, 1, 0), neues.zellspannungen),
        **packpfade("NeuMb31", "disconnected", (None,) * 11, (None,) * 16),
    }


def packpfade(
    pack: str, zustand: str, werte: tuple[float | None, ...], zellen: tuple[float | None, ...]
) -> dict[str, float | str | None]:
    namen = (
        "MaxChargeCurrent",
        "Voltage",
        "Current",
        "Soc",
        "ChargeCycles",
        "MosTemperature",
        "Temperature1",
        "Temperature2",
        "AllowToCharge",
        "AllowToDischarge",
        "Balancing",
    )
    benannt = {"State": zustand, **dict(zip(namen, werte, strict=True))}
    benannt |= {f"Cell{nummer}": spannung for nummer, spannung in enumerate(zellen, start=1)}
    return {f"/Packs/{pack}/{name}": wert for name, wert in benannt.items()}


def test_alarme_stehen_fuer_die_batterie_und_je_pack() -> None:
    anlage = Anlage()
    anlage.messungen[ALT_LF304] = replace(RUHIG, alarme={"LowSoc": 2})

    werte = dbus_werte(anlage.laufen(1))

    assert {pfad: wert for pfad, wert in werte.items() if "/Alarms/" in pfad and wert} == {
        "/Alarms/LowSoc": 2,
        "/Packs/AltLf304/Alarms/LowSoc": 2,
    }
    assert {pfad for pfad in werte if pfad.startswith("/Alarms/")} == {f"/Alarms/{name}" for name in ALARMNAMEN}
    assert "/Packs/AltLf304/Alarms/BmsCable" not in werte
