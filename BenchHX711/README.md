# SmartLadder — current bench setup

This is the bench-only sketch for the current hardware:

- 2 × analog 3-axis accelerometer modules
- 1 × HX711 weight sensor
- 1 × buzzer on ND6
- PC bridge server in `..\tools\pc_server` (Nano USB serial -> browser)

The full SmartLadder firmware is back in the repository root (`SmartLadder.ino`
and the `SmartLadder\` Arduino sketch folder). The earlier trim is archived at
`..\IERG4230-SmartLadder-unused-20261214-232401.zip`.

## Wiring (Nano on the IERG4230 project board)

Colour header rows (top to bottom): `NA0 NA1 NA2 NA3 NA6 NA7 ND3 ND4 ND5 ND6`.
NA4/NA5 are the separate I2C pins and are not on this header. ND7 is SW12.

| Device signal | Header row | Nano pin |
|---|---|---|
| Accel #1 X | NA0 | A0 |
| Accel #1 Y | NA1 | A1 |
| Accel #1 Z | NA2 | A2 |
| Accel #2 X | NA3 | A3 |
| Accel #2 Y | NA6 | A6 |
| Accel #2 Z | NA7 | A7 |
| HX711 DT  | ND3 | D3 |
| HX711 SCK | ND4 | D4 |
| Buzzer    | ND6 | D6 |

Supplies: HX711 VCC -> 3V3 and GND -> GND; accelerometer modules and buzzer -> 3V3 and GND.
HX711 uses Channel A = left and Channel B = right (one HX711 board, two load-cell channels).
ND5 is unused. NA4/NA5 stay free (Wire.begin() is not used by this sketch).

## Firmware

Open `BenchHX711\BenchHX711.ino` in Arduino IDE. Select:

- Board: **Arduino Nano**
- Processor: **ATmega328P (Old Bootloader)** (required on this clone Nano)
- Port: the CH340 port (was **COM8** during bring-up)

Serial is **115200 baud**. The sketch prints the line parsed by the PC server:

```
L:0.0g R:0.0g Tilt:0.0d H:--cm |a|:1.00g Alm:OK link:0
```

- `Tilt` and `|a|` are measured relative to the pose at power-on, so power the
  board with the rig standing still. Tilt reads 0.0° and |a| reads 1.00 g.
- A channel pinned near 0 V or 5 V at boot is reported as `[#n DEAD]`.
- HX711 is tared at boot (Channel A gain 128, then Channel B gain 32).
- The buzzer sounds a 200 ms / 600 ms beep on alarm.
- `PIN_HX711_SCK`, `PIN_HX711_DT` and `PIN_BUZZER` are the three macros at the
  top of `BenchHX711.ino` if the wiring is ever moved.
- `link:0` is the legacy Nano↔ESP I2C field; this bench does not use an ESP.
  The PC server ignores its value and talks to the Nano over USB serial.

## PC bridge server

Close Arduino IDE's Serial Monitor first; the COM port is exclusive.

```bat
tools\pc_server\SmartLadder.bat
```

The launcher uses the bundled `tools\pc_server\python` (Python 3.11 + pyserial),
auto-detects the CH340 Nano, serves the dashboard at **http://127.0.0.1:8766/**
and stores history in `tools\pc_server\ladder.db`.

To force the port or see raw serial lines:

```bat
tools\pc_server\SmartLadder.bat --com COM8 --debug
```

Verified 2026-12-14: the server auto-detected COM8 (USB-SERIAL CH340), read the
Nano's 115200 baud line and `/api/status` returned the live tilt/|a| values.

## Current bring-up note

At boot on 2026-12-14 the raw accelerometer counts were:

- #1: `347 221 214` (X/Y/Z) — all three channels alive
- #2: `495 422 14` (X/Y/Z) — Z is at 14 counts (~0.07 V), flagged `[#2 DEAD]`;
  check the NA7 (A7) wire/contact on that module before trusting its tilt.

HX711 boot offsets printed `A=0 B=0` with no load applied; the serial path is
verified but a loaded weight reading still needs a physical test (put a known
mass on the load cell and check `L:`/`R:` in the serial monitor/server).
