# JK BMS: what is known about the protocol

Applies to hardware 11.XW (software 11.25) and 11.XA (software 11.48) at the serial port with 115200 baud.
As of 2026-12-24.

## Sources

- [Manufacturer's description V2.5](http://www.jk-bms.com/en/Upload/2023-12-05/1702131628.pdf):
  frame, commands and field IDs
- [Field list in the project syssi/esphome-jk-bms](https://github.com/syssi/esphome-jk-bms/blob/main/docs/protocol-design-uart-ttl-gps-port.md)
- [Modbus description V1.0 for firmware 11.36](https://www.jkbms.net/downloads/files/jk-bms-com-archive-2026.09/JKBMS-RS485-Modbus-Protocol-V1.0-Firmware-V11.36.pdf)

## Measured

| Question | Result | Checked on |
|---|---|---|
| Reading a single field (command `0x03`) | works, 22 to 70 instead of 291 bytes | 11.25 and 11.48 |
| Modbus on this port (address 1) | no response | 11.25 and 11.48 |
| Undocumented fields `0x88`, `0x8D`, `0xC1` to `0xFF` | do not exist: always the same empty response of 20 bytes without a field | 11.48 |
| Polling at an interval of 100 ms | 150 of 150 answered | 11.48 |
| New current reading | about every 0.67 s | 11.48 |
| Resolution of the current | about 0.2 A, although sent in 0.01 A | 11.25 and 11.48 |
| Field `0xAD` | calibration factor of the current in thousandths, the same value is in the BLE frame with the readings from byte 218 | 11.25 and 11.48 |
| Pack voltage | equals the sum of the cell voltages to within 8 mV | 11.25 and 11.48 |
| Field `0x89` | Ah charged over the lifetime (cycles × capacity), not the remaining charge | 11.25 and 11.48 |

Polling more often than about every 0.7 s therefore yields no new current values.

## Bluetooth LE

There the packs speak the protocol `JK02_32S` as described by
[syssi](https://github.com/syssi/esphome-jk-bms/blob/main/docs/protocol-design-ble.md). Checked on 11.25 and 11.48, at
the same time as the serial port:

| Quantity | Serial | Bluetooth |
|---|---|---|
| Current | 0.01 A, decimals cut off | 0.001 A, but the same measuring steps of about 0.2 A |
| Temperature | whole degrees, **cut off**: 18.7 °C arrives as 18 | 0.1 °C |
| Voltage | 0.01 V | 0.001 V |
| State of charge | whole percent | also remaining capacity in mAh |
| New readings | on request | by themselves about every 0.55 s |
| Only here | | resistance of each cell wire, balancer current, short-circuit alarms, number of power-ons |

The protection limits agree on both paths, except for decimals that are cut off. Bluetooth thus does not measure more
accurately, it only sends more digits and more fields.

`tools/ble_receiver` is one-off firmware for this, for an ESP32-S3 board with ESPAltherma. Caution: the responses contain
device passwords and the serial number. Apart from reading, it can only disconnect or reconnect a pack and set the heat
lockout. It reconnects a disconnected pack by itself after eight minutes.

## Writing

| Path | Result | Checked |
|---|---|---|
| Serial, command `0x02`, preceded by `0x05` without a password | The BMS acknowledges but **does not adopt the value**. `0x05` gets no response. An acknowledgement is therefore no proof | 11.48 with field `0xB1` |
| Bluetooth, registers `0x14` and `0x15` (charge lockout in heat, tenths of a degree) | adopted, without a password | 11.25 and 11.48 |
| Bluetooth, registers `0x1D` and `0x1E` (charging and discharging, 0 or 1) | adopted, without a password. The switch state in field `0x8C` follows within 1 to 4 seconds | 11.25 and 11.48 |

The charge lockout itself appears in the serial field `0xA3`, its release threshold only via Bluetooth.

## Accuracy of the current measurement

`tools/calibration_experiment.py` charges with about 80 A and compares the packs with the MultiPlus, first all of them,
then without one at a time. Means over two minutes:

| Situation | MultiPlus | Alt LF304 | Neu MB31 | Neu LF304 | MultiPlus versus sum |
|---|---|---|---|---|---|
| all packs | 83.67 A | 27.47 A | 29.22 A | 27.40 A | −0.5 % |
| without Neu MB31 | 83.08 A | 41.47 A | disconnected | 42.46 A | −1.0 % |
| without Alt LF304 | 80.36 A | disconnected | 43.25 A | 37.43 A | −0.4 % |

This gives correction factors of 0.994 (Alt LF304), 1.005 (Neu MB31) and 0.986 (Neu LF304), statistically accurate to
0.5 to 0.7 %. The unknown tolerance of the MultiPlus comes on top. A correction is not worthwhile.

## Do not touch

`0xBB` (restart), `0xBC` (factory reset), `0xBD` (firmware update) as well as `0xBE` and `0xBF` trigger actions or can
only be written. `tools/read_requests.py` rejects them and knows no write commands.

## Firmware

The manufacturer publishes firmware only for the PB series, not for 11.x. The files PB1A V19.31, PB1A V19.36 and PBD6A
V22.07 are encrypted throughout (entropy 7.997 bits per byte).
