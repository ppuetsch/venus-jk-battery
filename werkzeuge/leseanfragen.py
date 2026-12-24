"""Baut Leseanfragen für die beiden dokumentierten Protokolle der JK-BMS.

Schreibende Befehle gibt es hier absichtlich nicht. Die Kennungen 0xBB bis 0xBF lösen Neustart,
Werksreset und Firmware-Update aus und werden deshalb auch zum Lesen abgelehnt.
"""

from venus_jk_battery.leseanfrage import nw_anfrage
from venus_jk_battery.telegramm import Feldkennung

EINZELNES_FELD_LESEN = 0x03
GEFAEHRLICHE_KENNUNGEN = range(0xBB, 0xC0)

MODBUS_REGISTER_LESEN = 0x03
MODBUS_CRC_POLYNOM = 0xA001


def feld_lesen(kennung: Feldkennung) -> bytes:
    if kennung in GEFAEHRLICHE_KENNUNGEN:
        raise ValueError(f"Kennung 0x{kennung:02x} löst eine Aktion im BMS aus")
    return nw_anfrage(EINZELNES_FELD_LESEN, kennung)


def modbus_crc(inhalt: bytes) -> bytes:
    rest = 0xFFFF
    for byte in inhalt:
        rest ^= byte
        for _ in range(8):
            rest = (rest >> 1) ^ MODBUS_CRC_POLYNOM if rest & 1 else rest >> 1
    return rest.to_bytes(2, "little")


def modbus_register_lesen(adresse: int, register: int, anzahl: int) -> bytes:
    kopf = bytes([adresse, MODBUS_REGISTER_LESEN])
    inhalt = kopf + register.to_bytes(2, "big") + anzahl.to_bytes(2, "big")
    return inhalt + modbus_crc(inhalt)
