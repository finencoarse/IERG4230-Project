# IERG4230 SmartLadder — branch `connection-trial`

> **Bench override (2026-12-14):** `Config.h` now matches the current bench:
> HX711 DT = **ND3/D3**, SCK = **ND4/D4**; buzzer = **ND6/D6**; `USE_ULTRASONIC 0`
> and `USE_OLED 0` (no HC-SR04, no OLED). The Nano build reads the two analog 3-axis accelerometers on
> NA0/NA1/NA2 and NA3/NA6/NA7 (sensor #2 Z is taken from sensor #1's NA2 via
> `ACCEL_SHARE_Z 1` because NA7 is dead) and reports per-sensor roll/pitch angles (relative
> to the power-on pose) on the serial link, PC dashboard and ESP web. The ESP8266 build
> keeps the original LIS3DSH I²C path. The sections below describe the original
> main-board wiring.

Everything here is the `feature/event-log` firmware plus the fixes and the
bench setup worked out on 2025-12-06. The full reasoning is in
[SMARTLADDER-WIRING.md](SMARTLADDER-WIRING.md); this file is the short version.

## What changed in the firmware

| # | File | Bug |
|---|---|---|
| 1 | `Buzzer.cpp` | on the Nano `PIN_BUZZER == PIN_LED_ALARM == 3`, so the "LED off" write held the **buzzer on from boot** |
| 2 | `SmartLadder.ino`, `LadderSensors.*` | nothing ever called `Wire.begin(sda, scl, 0x42)` / `onReceive`, so the Nano→ESP frame had **no reader** and `link:` could only ever be `2` |
| 3 | `SmartLadder.ino` | the gateway build still polled the shared sensors → two I²C masters on one bus |
| 4 | `LadderWeb.cpp` | `/api/status` had no link health, `/api/tare` clocked absent hardware |
| 5 | `AlarmManager.cpp` | OLED ACK countdown underflowed before the state flag flipped |
| 6 | `config.h` → `Config.h` | `#include "Config.h"` vs a lowercase file — Windows-only build |
| 7 | `Config.h` | pin comments contradicted the board silk-screen |

`Config.h` now has `USE_NANO_LINK` (ESP build): 1 = ESP is the I²C **slave**
at 0x42 and reads no sensor itself, 0 = single-board ESP build.

## New files

| Path | What |
|---|---|
| `AnalogBridge/` | sketch for the **current bench wiring**: 2 analog 3-axis modules on NA0-NA2 + NA3/NA6/NA7, HC-SR04 on ND3/ND4, buzzer on ND7. Prints the line `tools/pc_server/ladder_server.py` parses |
| `TestNanoPins/` | bring-up test: I²C scan (expect 0x1D + 0x3C), SW11 polarity, raw ADC |
| `tools/flash.ps1` | compile + upload with the arduino-cli bundled in Arduino IDE 2.x |
| `sim/` | host tests (no board): link frame layout, the real `applyLinkPacket()`, the PC bridge over simulated serial, both dashboards' JS |
| `docs/` | board header photo + dashboard screenshots |

## Build / flash

The repository root is **not** a valid Arduino sketch folder (`SmartLadder.ino`
must sit in a folder called `SmartLadder`). Copy the `.ino/.cpp/.h` files into
`SmartLadder\` or work from the packaged copy.

```powershell
powershell -ExecutionPolicy Bypass -File tools\flash.ps1 -List
powershell -ExecutionPolicy Bypass -File tools\flash.ps1 -Board nano
powershell -ExecutionPolicy Bypass -File tools\flash.ps1 -Board esp -CompileOnly
```

The clone Nano on the bench needs the **old bootloader**:
`--fqbn arduino:avr:nano:cpu=atmega328old`, otherwise avrdude fails with
`not in sync: resp=0x0a`.

```powershell
powershell -ExecutionPolicy Bypass -File sim\run_all.ps1   # host tests
```

## Known hardware state (2025-12-06)

* accel #1 read 0.55–0.76 V on all three axes at boot → not contacting;
* accel #2 Z (NA7) read 0.07 V → dead wire;
* weight #1/2 still no input →code problem still not found;
* HC-SR04 never returned an echo on ND3/ND4 → check TRIG/ECHO and 5 V;
* buzzer sits on ND7, which is also switch SW12.
