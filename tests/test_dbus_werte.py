from bausteine import NEU_MB31, PACKS, Anlage

from venus_jk_battery.dbus_werte import dbus_werte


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
