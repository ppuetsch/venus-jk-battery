"""Übersetzt den Batteriestand in die Pfade, unter denen Venus und Home Assistant ihn lesen."""

from venus_jk_battery.batterie import Batteriestand
from venus_jk_battery.lage import Lage
from venus_jk_battery.messung import ZELLENZAHL, Messung
from venus_jk_battery.packs import PACKS, Pack
from venus_jk_battery.spannung import ENTLADESCHLUSSSPANNUNG
from venus_jk_battery.stromgrenzen import ladegrenzen_je_pack

type Pfad = str
type Wert = float | str | None
type Werte = dict[Pfad, Wert]

ALARMNAMEN = (
    "LowVoltage",
    "HighVoltage",
    "LowCellVoltage",
    "HighCellVoltage",
    "LowSoc",
    "HighChargeCurrent",
    "HighDischargeCurrent",
    "CellImbalance",
    "InternalFailure",
    "HighChargeTemperature",
    "LowChargeTemperature",
    "HighTemperature",
    "LowTemperature",
    "HighInternalTemperature",
    "BmsCable",
)


def dbus_werte(stand: Batteriestand) -> Werte:
    """Liefert immer dieselben Pfade. Unbekanntes ist None, Venus zeigt es dann als nicht verfügbar."""
    packwerte = [_packwerte(pack, stand.lage) for pack in PACKS]
    werte = _messwerte(stand) | _grenzen(stand) | _module(stand.lage) | _extremwerte(stand.lage)
    werte |= {f"/Alarms/{name}": stand.alarme.get(name, 0) for name in ALARMNAMEN}
    return werte | {pfad: wert for werte_des_packs in packwerte for pfad, wert in werte_des_packs.items()}


def _messwerte(stand: Batteriestand) -> Werte:
    leistung = None if stand.spannung is None or stand.strom is None else stand.spannung * stand.strom
    fehlmenge = None if stand.ladestand is None else stand.kapazitaet_ah * (stand.ladestand / 100 - 1)
    temperaturen = [grad for messung in stand.lage.sichtbare.values() for grad in messung.zelltemperaturen]
    return {
        "/Dc/0/Voltage": _gerundet(stand.spannung, 2),
        "/Dc/0/Current": _gerundet(stand.strom, 2),
        "/Dc/0/Power": _gerundet(leistung, 0),
        "/Dc/0/Temperature": _gerundet(sum(temperaturen) / len(temperaturen), 1) if temperaturen else None,
        "/Soc": _gerundet(stand.ladestand, 1),
        "/InstalledCapacity": stand.kapazitaet_ah,
        "/ConsumedAmphours": _gerundet(fehlmenge, 1),
        "/Balancing": int(any(messung.balanciert for messung in stand.lage.sichtbare.values())),
    }


def _grenzen(stand: Batteriestand) -> Werte:
    return {
        "/Info/MaxChargeVoltage": _gerundet(stand.ladespannung, 2),
        "/Info/BatteryLowVoltage": ENTLADESCHLUSSSPANNUNG,
        "/Info/MaxChargeCurrent": _gerundet(stand.ladegrenze, 1),
        "/Info/MaxDischargeCurrent": _gerundet(stand.entladegrenze, 1),
        "/Io/AllowToCharge": int(stand.ladegrenze > 0),
        "/Io/AllowToDischarge": int(stand.entladegrenze > 0),
    }


def _module(lage: Lage) -> Werte:
    messungen = lage.sichtbare.values()
    return {
        "/System/NrOfCellsPerBattery": ZELLENZAHL,
        "/System/NrOfModulesOnline": len(lage.sichtbare),
        "/System/NrOfModulesOffline": len(PACKS) - len(lage.sichtbare),
        "/System/NrOfModulesBlockingCharge": sum(not messung.laden_frei for messung in messungen),
        "/System/NrOfModulesBlockingDischarge": sum(not messung.entladen_frei for messung in messungen),
    }


def _extremwerte(lage: Lage) -> Werte:
    zellen = [
        (spannung, f"{pack.kennung} {nummer}")
        for pack, messung in lage.sichtbare.items()
        for nummer, spannung in enumerate(messung.zellspannungen, start=1)
    ]
    temperaturen = [
        (grad, f"{pack.kennung} T{nummer}")
        for pack, messung in lage.sichtbare.items()
        for nummer, grad in enumerate(messung.zelltemperaturen, start=1)
    ]
    niedrigste, hoechste = min(zellen, default=(None, None)), max(zellen, default=(None, None))
    kaelteste, waermste = min(temperaturen, default=(None, None)), max(temperaturen, default=(None, None))
    return {
        "/System/MinCellVoltage": niedrigste[0],
        "/System/MinVoltageCellId": niedrigste[1],
        "/System/MaxCellVoltage": hoechste[0],
        "/System/MaxVoltageCellId": hoechste[1],
        "/System/MinCellTemperature": kaelteste[0],
        "/System/MinTemperatureCellId": kaelteste[1],
        "/System/MaxCellTemperature": waermste[0],
        "/System/MaxTemperatureCellId": waermste[1],
    }


def _packwerte(pack: Pack, lage: Lage) -> Werte:
    messung = lage.sichtbare.get(pack)
    ladegrenze = _gerundet(ladegrenzen_je_pack(lage).get(pack), 1)
    werte = {"State": _zustand(pack, lage), "MaxChargeCurrent": ladegrenze} | _messwerte_des_packs(messung)
    return {f"/Packs/{pack.kennung}/{name}": wert for name, wert in werte.items()}


def _zustand(pack: Pack, lage: Lage) -> str:
    if pack in lage.sichtbare:
        return "online"
    return "disconnected" if pack in lage.getrennte else "silent"


def _messwerte_des_packs(messung: Messung | None) -> Werte:
    if messung is None:
        return dict.fromkeys(_messwerte_des_packs(LEERE_MESSUNG))
    return {
        "Voltage": messung.spannung,
        "Current": messung.strom,
        "Soc": messung.ladestand,
        "ChargeCycles": messung.ladezyklen,
        "MosTemperature": messung.temperatur_mosfet,
        "Temperature1": messung.zelltemperaturen[0],
        "Temperature2": messung.zelltemperaturen[1],
        "AllowToCharge": int(messung.laden_frei),
        "AllowToDischarge": int(messung.entladen_frei),
        "Balancing": int(messung.balanciert),
        **{f"Cell{nummer}": spannung for nummer, spannung in enumerate(messung.zellspannungen, start=1)},
        **{f"Alarms/{name}": messung.alarme.get(name, 0) for name in ALARMNAMEN if name != "BmsCable"},
    }


LEERE_MESSUNG = Messung(
    zellspannungen=(0.0,) * ZELLENZAHL,
    temperatur_mosfet=0,
    zelltemperaturen=(0, 0),
    spannung=0,
    strom=0,
    ladestand=0,
    ladezyklen=0,
    kapazitaet=0,
    laden_frei=False,
    entladen_frei=False,
    balanciert=False,
    alarme={},
    herstelldatum="",
    version="",
)
"""Liefert nur die Namen der Werte für Packs, die nicht antworten."""


def _gerundet(wert: float | None, stellen: int) -> float | None:
    return None if wert is None else round(wert, stellen)
