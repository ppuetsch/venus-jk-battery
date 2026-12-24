# JK-BMS: Was über das Protokoll bekannt ist

Gilt für die Hardware 11.XW (Software 11.25) und 11.XA (Software 11.48) am seriellen Anschluss mit
115200 Baud. Stand: 2026-12-24.

## Quellen

- [Herstellerbeschreibung V2.5, Englisch](http://www.jk-bms.com/en/Upload/2023-12-05/1702131628.pdf):
  Rahmen, Befehle und Feldkennungen
- [Feldliste im Projekt syssi/esphome-jk-bms](https://github.com/syssi/esphome-jk-bms/blob/main/docs/protocol-design-uart-ttl-gps-port.md)
- [Modbus-Beschreibung V1.0 für Firmware 11.36](https://www.jkbms.net/downloads/files/jk-bms-com-archive-2026.09/JKBMS-RS485-Modbus-Protocol-V1.0-Firmware-V11.36.pdf)

## Gemessen

| Frage | Ergebnis | Geprüft an |
|---|---|---|
| Einzelnes Feld lesen (Befehl `0x03`) | funktioniert, 22 bis 70 statt 291 Byte | 11.25 und 11.48 |
| Modbus auf diesem Anschluss (Adresse 1) | keine Antwort | 11.25 und 11.48 |
| Undokumentierte Felder `0x88`, `0x8D`, `0xC1` bis `0xFF` | gibt es nicht: überall dieselbe leere Antwort aus 20 Byte ohne Feld | 11.48 |
| Abfragen im Abstand von 100 ms | 150 von 150 beantwortet | 11.48 |
| Neuer Strommesswert | etwa alle 0,67 s | 11.48 |
| Auflösung des Stroms | etwa 0,2 A, obwohl in 0,01 A übertragen | 11.25 und 11.48 |
| Feld `0xAD` | Kalibrierfaktor des Stroms in Tausendsteln, derselbe Wert steht im BLE-Rahmen mit den Messwerten ab Byte 218 | 11.25 und 11.48 |
| Packspannung | entspricht der Summe der Zellspannungen auf 8 mV genau | 11.25 und 11.48 |
| Feld `0x89` | geladene Ah über die Lebensdauer (Zyklen × Kapazität), nicht die Restladung | 11.25 und 11.48 |

Häufiger als etwa alle 0,7 s abzufragen, bringt also keine neuen Stromwerte.

## Bluetooth LE

Die Packs sprechen dort das Protokoll `JK02_32S`, wie es
[syssi](https://github.com/syssi/esphome-jk-bms/blob/main/docs/protocol-design-ble.md) beschreibt. Geprüft an
11.25 und 11.48, gleichzeitig mit dem seriellen Anschluss:

| Größe | Seriell | Bluetooth |
|---|---|---|
| Strom | 0,01 A, Nachkommastellen abgeschnitten | 0,001 A, aber dieselben Messstufen von etwa 0,2 A |
| Temperatur | ganze Grad, **abgeschnitten**: 18,7 °C kommt als 18 an | 0,1 °C |
| Spannung | 0,01 V | 0,001 V |
| Ladestand | ganze Prozent | zusätzlich Restkapazität in mAh |
| Neue Messwerte | auf Anfrage | von selbst etwa alle 0,55 s |
| Nur hier | | Widerstand je Zellleitung, Balancer-Strom, Alarme für Kurzschluss, Zahl der Einschaltungen |

Die Schutzgrenzen stimmen auf beiden Wegen überein, bis auf abgeschnittene Nachkommastellen. Bluetooth misst
also nicht genauer, es überträgt nur mehr Stellen und mehr Felder.

`werkzeuge/ble_empfaenger` ist eine Einmal-Firmware dafür, für ein ESP32-S3-Board mit ESPAltherma. Sie sendet
nur die Leseabfragen `0x96` und `0x97`. Achtung: Die Antworten enthalten Gerätepasswörter und Seriennummer.

## Nicht anfassen

`0xBB` (Neustart), `0xBC` (Werksreset), `0xBD` (Firmware-Update) sowie `0xBE` und `0xBF` lösen Aktionen
aus oder sind nur schreibbar. `werkzeuge/leseanfragen.py` lehnt sie ab und kennt keine Schreibbefehle.

## Firmware

Der Hersteller veröffentlicht Firmware nur für die PB-Serie, nicht für 11.x. Die Dateien PB1A V19.31, PB1A
V19.36 und PBD6A V22.07 sind durchgehend verschlüsselt (Entropie 7,997 Bit je Byte).
