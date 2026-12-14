# SmartLadder — what it is, what the pins do, and how to wire it

> **Bench override (2026-12-14):** `Config.h` now matches the current bench:
> HX711 DT = **ND3/D3**, SCK = **ND4/D4**; buzzer = **ND6/D6**; `USE_ULTRASONIC 0`
> and `USE_OLED 0` (no HC-SR04, no OLED). The Nano build reads the two analog 3-axis accelerometers on
> NA0/NA1/NA2 and NA3/NA6/NA7 (sensor #2 Z is taken from sensor #1's NA2 via
> `ACCEL_SHARE_Z 1` because NA7 is dead) and reports per-sensor roll/pitch angles (relative
> to the power-on pose) on the serial link, PC dashboard and ESP web. The ESP8266 build
> keeps the original LIS3DSH I²C path. The original main-board wiring below is
> kept for reference.

Written 2025-12-05 against the `IERG4230-Project-feature-event-log` checkout.
Every hardware statement below is taken from the course documents in
`Desktop\Work Files\IERG4230\Project` and `\Admin`, not from guesswork:

| Claim | Source |
|---|---|
| Header layout [DAT][5V][GND][3V3], rows NA0…ND6 | *Main Project Board (2025-26)* p.3–4 (photo + legend) |
| Colour code 5V=Red, 3V3=Yellow, GND=Black, DAT=White | *lab1* p.9, board p.3 |
| SW66 UP = I2C between ESP and Nano disconnected | board p.4 callout |
| SW11→ND2, SW12→ND7, LED1→ND3, LED2→ND5, LED3→ND6 | board p.4 |
| SW53→GPIO4(D2), SW54→GPIO5(D1), LED4→GPIO15(D8), LED5→GPIO14(D5) | board p.4 |
| Module supply rails (buzzer 3.3V, HX711 3.3V, HC-SR04 5V, LIS3DSH/OLED 3.3V I²C) | *Mini-project materials* p.15–17 |
| SW1 must be ON; USB alone does not power the board | *Notice to Exp. 1* p.3 |

---

## 1. What this project actually is

Two firmwares from one sketch folder, chosen at compile time by
`ARDUINO_ARCH_ESP8266` vs `__AVR__`:

```
        ┌──────────────────────────── Arduino Nano (IERG4230 board) ─────────┐
HX711 ──┤ A0/A1   left+right load cells (Ch A gain 128 / Ch B gain 32)      │
HC-SR04 ┤ A2/A3   trig / echo -> climber height                              │
LIS3DSH ┼ A4/A5   I2C 0x1D  -> tilt, |a|, free-fall + impact                 │
OLED    ┼ A4/A5   I2C 0x3C  -> local status screen                           │
Buzzer  ┤ ND3     alarm patterns (LED1 lights with it, hard-wired)           │
SW11    ┤ ND2     ACK button, long-press = tare                              │
        └───────────────────────┬────────────────────────────────────────────┘
                                │ I2C, Nano = master, 26-byte frame / 500 ms
                                │ ESP = slave 0x42   (SW66 must be ON)
        ┌───────────────────────┴──────────── ESP8266-12E/F ─────────────────┐
        │ WiFi STA "AP1" -> web dashboard, SPIFFS event log, alarm manager,  │
        │ buzzer/OLED state mirror. With USE_NANO_LINK=1 it reads no sensor. │
        └────────────────────────────────────────────────────────────────────┘
```

**Why the split matters:** the ESP8266 header on this board exposes only
GPIO15, 14, 4, 5, 1, 3 (six pins, §5) — four of them already carry SW53 (GPIO4),
SW54 (GPIO5), LED4 (GPIO15) and LED5 (GPIO14), and two are the serial console.
The sensors need six pins of their own (2 + 2 + 1 + 1). There is no room, and
SW53/SW54 pull their pin to GND when pressed, which would fight an output.
So: **Nano owns the sensors, ESP owns the network.** That is exactly what the
`USE_NANO_LINK` build does.

---

## 2. The board, decoded

The 10×4 header next to the Nano is one row per Nano pin. Each **row** is:

```
   DAT    5V    GND   3V3
  (white) (red) (black) (yellow)
     │      │      │      │
    NA0 ────┴──────┴──────┘      ← one module connector plugs in here
```

Rows, top to bottom, exactly as silk-screened:
`NA0 NA1 NA2 NA3 NA6 NA7 ND3 ND4 ND5 ND6`.

![The 4-column header beside the Nano](docs/header-rows.png)

*Close-up of the header: white DAT, red 5V, black GND, yellow 3V3, one row per
Nano pin (NA0 … ND5 visible).*

![IERG4230 main project board](docs/board-overview.png)

*The whole board (course slide p.4): Nano socket, ESP8266 socket, SW66 above
the ESP, SW11/SW12 and LED1-3 along the bottom edge.*

| Board feature | Fact | Consequence for you |
|---|---|---|
| **SW66** | UP disconnects SDA/SCL between Nano and ESP | link dead, Nano prints `link:2` |
| **SW11 / SW12** | ND2 / ND7 | SW11 is the ACK button, no wire needed; firmware assumes it pulls to GND (`TestNanoPins` proves it) |
| **LED1/2/3** | ND3 / ND5 / ND6 | ND3 is shared with the buzzer (fine, it mirrors) |
| **I2C 2510 plugs** | 4 white connectors, keyed with a yellow mark | OLED + LIS3DSH go here, not to the colour header |
| **NA4/NA5** | A4/A5 = hardware I2C (SDA/SCL) | fixed, do not move |
| **NA6/NA7** | analog input only | can read HX711 DOUT (input), can never drive SCK |
| **SW1** | main power switch | board is dead on USB alone |

Plug orientation: the module's **yellow** edge goes to the **yellow (3V3)**
column. The plugs are keyed, but the wiring inside the cable is what matters
(see §4).

---

## 3. Pin map the firmware uses (Nano)

| Signal | Macro in `Config.h` | Nano pin | Header row | Module pin | Rail used |
|---|---|---|---|---|---|
| HX711 clock | `PIN_HX711_SCK` | A0 | **NA0 · DAT** | SCK | – |
| HX711 data | `PIN_HX711_DT_L` | A1 | **NA1 · DAT** | DT (DOUT) | – |
| Ultrasonic trig | `PIN_US_TRIG` | A2 | **NA2 · DAT** | TRIG | – |
| Ultrasonic echo | `PIN_US_ECHO` | A3 | **NA3 · DAT** | ECHO | – |
| Buzzer | `PIN_BUZZER` | D3 | **ND3 · DAT** | I/O | 3V3 + GND |
| ACK button | `PIN_ACK_BTN` | D2 | *no wire* | SW11 on the board | – |
| OLED + LIS3DSH | `PIN_I2C_SDA/SCL` | A4/A5 | 2510 I²C plugs | SDA/SCL | 3V3 + GND |
| Load cell (2nd board) | `PIN_HX711_DT_R` | A6 | NA6 · DAT | DT | – |
| Second trigger | – | D4 | ND4 · DAT | – | – |

**Still free on the Nano:** NA6, NA7, ND4, ND5, ND6 (ND7 is SW12).
That is where a second load cell, a gas sensor or a second button goes.

`USE_DUAL_HX711 0` (the default) means *one* HX711 board reading channel A
for the left rail and channel B for the right rail — matching the HX711-BF
schematic (JC8: A+/A− and B+/B−). Set it to `1` only if you physically have
two HX711 boards.

---

## 4. How to plug each module in

### Rule
One header row gives you **one** Nano signal plus 5V, GND and 3V3. A 4-pin
module plug therefore fits one row and carries one signal.

### Single-signal modules — plug straight into the row
* **Buzzer (C6)**: row **ND3**. 1 signal, 3V3, GND. (LED1 lights with it.)
* **OLED (C12)** and **LIS3DSH (C9)**: white 2510 **I²C** connectors, not the
  colour header. Both live on the same two wires, addresses 0x3C and 0x1D.

### Two-signal modules — use two rows
**HC-SR04 (5 V)** and **HX711 (3.3 V)** need two I/O pins, so they cannot be
served by one 4-pin row. Wire them with four jumper leads from the module's own
pin header:

| Module | Wire to | Wire to |
|---|---|---|
| HC-SR04 VCC | row NA2 **5V** (red) | — |
| HC-SR04 GND | row NA2 **GND** (black) | — |
| HC-SR04 TRIG | row **NA2 DAT** | — |
| HC-SR04 ECHO | row **NA3 DAT** | — |
| HX711 VCC | row NA0 **3V3** (yellow) | — |
| HX711 GND | row NA0 **GND** (black) | — |
| HX711 SCK | row **NA0 DAT** | — |
| HX711 DT | row **NA1 DAT** | — |

> **Before you plug the supplied 4-pin cable into the colour header, buzz it
> out with a multimeter.** Those cables are built for modules with 2 signals
> (the course slide lists two "Digital input" positions for C16 and C17), and
> the header gives only one DAT per row — if the cable's second signal lands on
> the 5 V or 3V3 column you are shorting a module output to a rail. Four single
> jumper wires (above) are always safe.

### Orientation
The LIS3DSH Y axis is what the firmware calls "tilt" (`atan2(gy, sqrt(gx²+gz²))`).
Mount it so Y runs across the two rails (left→right). If tilt reads ~0° when the
ladder leans, rotate the module 90° and re-flash nothing — the maths stays, only
the mounting changes.

---

## 5. Voltage rules that will bite you

| Module | Supply | Signal level | Note |
|---|---|---|---|
| HX711 | **3V3** | DOUT 3.3 V, SCK driven by Nano 5 V | DOUT into a 5 V Nano is marginal (V_IH = 3.0 V) but works; 5 V into SCK exceeds the HX711's 3.6 V absolute max — in practice the module's series resistors absorb it. Add 1 kΩ in series on SCK/DT if you want it in spec. |
| HC-SR04 | **5V** | ECHO is 5 V | Direct into the Nano. **Never** into the ESP without a 1 k/2 k divider. |
| Buzzer (C6) | 3V3 | driven from a 5 V pin | module input, works; it is a transistor base, not a logic input |
| OLED / LIS3DSH | 3V3 | I²C | the AVR Wire library switches on its ~30 kΩ internal pull-ups (twi.c), so the bus idles near 5 V through 30 kΩ ≈ 60 µA into the 3.3 V parts. Ugly, out of spec, universally done in this lab and safe at that current. |

### The ESP8266 header is not a NodeMCU header

The silk next to the ESP socket reads `IO15-D8, IO14-D5, IO4-D2, IO5-D1,
TX-D6, RX-D7`. That is six pins: **GPIO15, 14, 4, 5, 1, 3** (+ A0). GPIO12 and
GPIO13 — NodeMCU "D6/D7", and the pins `Config.h` lists for the HX711 in the
non-gateway build — are **not labelled anywhere on this board**. So the ESP
half of this firmware can only ever read sensors through those six pins, two
of which are the serial console, and two of which carry SW53/SW54. Another
reason the Nano owns the hardware. If you ever need GPIO12/13, beep them out
with a continuity test from the module pad first.

Power budget on the board's 5 V rail: HX711 ≈ 1.5 mA, HC-SR04 ≈ 15 mA peak,
buzzer ≈ 30 mA, OLED ≈ 20 mA, ESP ≈ 80 mA peak. Fine from USB. **Do not** hang
a servo or a heater off 3V3.

---

## 6. What each pin actually outputs, and what the serial line means

| Sensor | Protocol | What you should see |
|---|---|---|
| HX711 | 2-wire bit-banged, 24-bit two's complement, 10 SPS | DOUT idles HIGH, drops LOW when a conversion is ready; 25 SCK pulses = next read is Ch A gain 128, 26 = Ch B gain 32 |
| HC-SR04 | 10 µs TRIG pulse, ECHO high for the round-trip time | `cm = µs / 58`; no echo → `pulseIn` returns 0 → `--` |
| LIS3DSH | I²C, auto-increment from 0x28, ±8 g, 0.24 mg/LSB | `|a| ≈ 1.00 g` at rest, tilt 0° flat |
| Buzzer | `tone()` square wave | nothing at boot (this was broken — see §9) |

**Nano serial, 115200, one line per second:**

```
L:12.3g R:45.6g Tilt:1.8d H:286.4cm |a|:1.01g Alm:OK link:0
 │        │         │        │          │        │      └─ Wire.endTransmission()
 │        │         │        │          │        │         0 = ESP ACKed the frame
 │        │         │        │          │        │         2 = nobody at 0x42
 │        │         │        │          │        │           (ESP not flashed, SW66 up)
 │        │         │        │          │        └─ alarm code, same strings as the web UI
 │        │         │        │          └─ |a| in g (1.00 = at rest)
 │        │         │        └─ height in cm, or -- when there is no echo
 │        │         └─ tilt in degrees
 │        └─ right load cell, grams, after tare
 └─ left load cell, grams, after tare
```

**ESP serial, same shape plus** `link:UP seq:1234` — `UP` = a frame arrived
within the last 3 s, `seq` = the Nano's counter. If `seq` stops rising the link
is dead even if it still says UP.

---

## 7. The Nano → ESP link

| Item | Value |
|---|---|
| Address | `0x42` (7-bit) |
| Direction | Nano = master/writer, ESP = slave/listener |
| Frame | 26 bytes, little endian, `static_assert` guarded in `LinkPacket.h` |
| Rate | every 500 ms (`LINK_PUSH_MS`) |
| Fields | magic 0xA5, version 1, seq, weightL/R (g), tilt×10, height (−1 invalid), accel×100, flags, alarm code, uptime |
| Bus | A4/A5 on the Nano ↔ ESP GPIO2/GPIO0, through SW66 |

Diagnosis by `link:` value: `0` good; `2` address not acknowledged (SW66 up,
ESP not flashed, SDA/SCL swapped); `3/4` the ESP NACKed mid-frame (its ISR was
too slow — should not happen now, the handler only copies bytes).

---

## 8. Bring-up order (do it in this order, it will save you hours)

1. **Power**: SW1 ON, Nano USB in, board LEDs light.
2. **`TestNanoPins`** (this folder): expect `0x1D` and `0x3C` in the scan.
   Press SW11 and watch the `SW11=` column go 1→0.
   *If it goes 1→1, your SW11 is wired to 3V3, not GND: set `BTN_ACTIVE_HIGH 1`
   and `BTN_USE_PULLUP 0`.*
3. **Each sensor alone**, using the course demos in `C16\HC-SR04` and
   `C17\HX711` (they print raw values and give you the calibration number).
4. **SmartLadder on the Nano**: serial must show plausible L/R/H/|a| and `link:2`.
5. **SW66 ON, flash the ESP**: its serial must show `link:UP` and a rising
   `seq`.
6. **Browser** to the printed IP: the dashboard, its event log, ACK and tare.

---

## 9. What was broken in the checkout (fixed in this copy)

| # | File | Bug | Effect | Fix |
|---|---|---|---|---|
| 1 | `Buzzer.cpp` | on the Nano `PIN_BUZZER == PIN_LED_ALARM == 3`; the ctor did `digitalWrite(3, HIGH)` "LED off" | **buzzer stuck on from boot**, and `silence()` re-enabled it | ctor drops the LED mirror when the pins are equal |
| 2 | `SmartLadder.ino` / `LadderSensors` | nothing ever called `Wire.begin(sda, scl, 0x42)` or `onReceive`; `LinkPacket.h` had no reader | the Nano's frame was never decoded — `link:` could only ever be 2 | ESP is now the slave at 0x42, ISR copies 26 bytes, `applyLinkPacket()` rebuilds the telemetry |
| 3 | `SmartLadder.ino` | in gateway mode the ESP still ran `sensors.begin()/update()` | two I2C masters on one bus → corrupted LIS3DSH reads | gateway build skips all local sensors and the local tare |
| 4 | `Config.h` | comment claimed ND4/NA4 are not on the header | you would look for pins that are there | comment now matches the silk-screen |
| 5 | `config.h` → `Config.h` | `#include "Config.h"` vs a file named `config.h` | builds on Windows, breaks on macOS/Linux CI | renamed to match |
| 6 | `AlarmManager.cpp` | countdown `ACK_ESCALATE_MS - (millis() - triggeredAtMs)` underflows before the state flag flips | OLED shows a huge number for one frame | clamped to 0 |
| 7 | `LadderWeb.cpp` | `/api/status` had no link health, `/api/tare` clocked absent hardware | a dead link looked like "all readings 0", and tare blocked the web server ~1 s | `"link":{"ok":..,"seq":..}` + a red banner in the fleet view; `/api/tare` answers "tare on Nano" in gateway mode |

Compile-verified, not hardware-verified:

```
arduino:avr:nano:cpu=atmega328   25604 B flash (83%)   822 B RAM (40%)
                                 + 1024 B OLED framebuffer at begin()
esp8266:esp8266:nodemcuv2       31692 B RAM (39%)      344360 B flash (32%)
```

**Host tests that actually execute the code** (`sim\run_all.ps1`, all pass):

| Test | Executes | Checks |
|---|---|---|
| `sim\test_link.cpp` | real `LinkPacket.h` | 26 bytes, field offsets 0…24, little-endian on the wire, negative weight/tilt/angles and `height=-1` survive |
| `sim\test_link_decode.cpp` | real `LadderSensors::applyLinkPacket()` | grams, tilt/10, imbalance %, latched fall, height → invalid, link timeout, bad magic/version rejected |
| `sim\test_pc_server.py` | real `tools/pc_server/ladder_server.py` | serial parser, all alarm codes, one log entry per *change*, `/api/status`, `/api/log`, `/api/peer` |
| `sim\extract_dashboard.mjs` | both dashboard copies | `node --check` on the embedded JavaScript |

That still cannot prove bus timing, the sensor drivers, WiFi, or the ESP's slave
ISR under load — those need the board.

---

## 10. Limits you should know about

* **No board was connected while I worked**, so everything here is static
  analysis plus a clean compile. The link code has never seen a real Nano.
* **Nano RAM is at 40 % + 1 KB for the OLED** = 1846 of 2048 B, leaving ~200 B
  of stack. That is the first suspect if the Nano resets when the OLED is on:
  set `USE_OLED 0` in `Config.h` (the web dashboard already shows everything).
* **Tare in gateway mode** is refused by `/api/tare` (it answers
  `{"ok":false}`); the real tare is the Nano's SW11 2.5 s long-press. A web →
  Nano command channel is not implemented, so the ESP cannot start it remotely.
* **ACK is per board.** The web ACK mutes the ESP's alarm; the Nano keeps its
  fall latch until its own SW11 is pressed (or it tares). The dashboard then
  shows "FALL DETECTED" in muted state, which is the intended semantics.
* **You cannot build the ESP half yet**: this machine's Arduino install has only
  `arduino:avr 1.8.8`. Add
  `https://arduino.esp8266.com/stable/package_esp8266com_index.json` in
  *Preferences → Additional Board Manager URLs*, install **esp8266 3.1.2**, then
  select *NodeMCU 1.0 (ESP-12E)*. (I used 3.1.2 to compile it.)
* **ESP IRAM sits at 94 %** with core 3.1.2 — normal for that core, but it is why
  the ESP build has no headroom for extra libraries.
* The checkout has **no `.git`** (it is an exported zip), so nothing here is
  version-controlled; keep the fixed copy or re-zip it.

---

## 11. Build + flash

```
# Nano (sensor node)
arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328 SmartLadder
arduino-cli upload  --fqbn arduino:avr:nano:cpu=atmega328 -p COM3 SmartLadder

# ESP8266 (gateway)
arduino-cli compile --fqbn esp8266:esp8266:nodemcuv2 SmartLadder
arduino-cli upload  --fqbn esp8266:esp8266:nodemcuv2 -p COM5 SmartLadder
```

Both boards are flashed from the **same folder**; `Config.h` decides which half
you get. Flash the Nano with the USB cable on the Nano's mini-USB port and the
ESP with the cable on the ESP's micro-USB port — the board has one of each.
