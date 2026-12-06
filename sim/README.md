# sim/ ??run the project without hardware

Everything here is host-side: no Arduino, no COM port, no WiFi.

| Test | What it actually executes | What it proves |
|---|---|---|
| `test_link.cpp` | the real `LinkPacket.h` | the 18-byte frame has the offsets both sketches assume, is little-endian on the wire, and survives negative weight/tilt/height |
| `test_link_decode.cpp` | the real `LadderSensors::applyLinkPacket()` from `../LadderSensors.cpp` | a Nano frame becomes the right telemetry: grams, tilt/10, height ?? ??invalid, imbalance %, latched fall, link timeout, rejection of a bad magic/version |
| `test_pc_server.py` | `../tools/pc_server/ladder_server.py` | the serial line parser, the alarm-code transitions, the event-log edge trigger, `/api/status`, `/api/log`, `/api/peer` and the served dashboard |
| `extract_dashboard.mjs` | both copies of the dashboard HTML (ESP `PROGMEM`, PC `r"""??""`) | the embedded JavaScript still parses (`node --check`) |

Run them all ??this machine has script execution disabled, hence the Bypass:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File sim\run_all.ps1
```

Expected tail:

```
=== 4/4 dashboard JS syntax (both copies) ===
  ok    ESP dashboard parses
  ok    PC dashboard parses
ALL HOST TESTS PASSED
```

Notes
* The sketch files live at the repository root, so the tests include `..`
  rather than `../SmartLadder`.
* `stub/` fakes `Arduino.h`, `Wire.h`, `Weight.h` and `MEMS3AXIS.h` so the real
  `LadderSensors.cpp` compiles on a PC. The stubs use the **same include guards**
  as the originals and are force-included with `-include`, so the file under test
  is the one in `..`, byte for byte.
* The ESP8266 build was compiled with a private core install in
  `..\..\.arduino` (557 MB, esp8266 3.1.2 + xtensa toolchain). It is only a
  compiler cache ??delete that folder if you do not need to rebuild the ESP half
  here.
* The tests cannot prove: bus timing on real hardware, the HX711 / LIS3DSH /
  HC-SR04 drivers, WiFi, or the ESP8266 slave ISR under load. Those need the board.
