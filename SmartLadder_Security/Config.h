#ifndef CONFIG_H
#define CONFIG_H

#include <Arduino.h>

// ===================== HARDWARE MODE =====================
// 0 = Single HX711 board using Ch A (Left, gain 128) & Ch B (Right, gain 32)
//     Matches your HX711-BF schematic (JC8: A+/A-, B+/B-).
// 1 = Two separate HX711 boards (Left on GPIO12, Right on GPIO4, shared SCK on GPIO13)
#define USE_DUAL_HX711 0

// 0 = HC-SR04 not fitted: its NA2/NA3 pins now carry two analog accelerometers.
// Keeps the ultrasonic trigger/echo code from driving/reading those analog pins.
#define USE_ULTRASONIC 0

// AVR Nano bench: two analog 3-axis accelerometers on all six ADC pins.
// The ESP8266 gateway build keeps the original LIS3DSH I2C path.
#if defined(__AVR__)
  #define USE_ANALOG_ACCEL 1
#else
  #define USE_ANALOG_ACCEL 0
#endif

// ===================== BOARD SELECT =====================
// The same firmware runs on two different boards:
//   ESP8266  : WiFi + web dashboard + flash event log (does everything)
//   Arduino Nano (IERG4230 project board): sensors only, streams to the ESP
//              over I2C (SW66 must be ON). No WiFi, no filesystem on AVR.
#if defined(ARDUINO_ARCH_ESP8266)
  #define BOARD_HAS_NETWORK 1
#elif defined(__AVR__)
  #define BOARD_HAS_NETWORK 0
#else
  #define BOARD_HAS_NETWORK 1
#endif

#if BOARD_HAS_NETWORK
// ===================== PIN ASSIGNMENTS (ESP8266-12E/F) =====================
// I2C Bus (SSD1306 OLED @ 0x3C + LIS3DSH @ 0x1D)
#define PIN_I2C_SDA        2    // GPIO2 (D4) - Boot HIGH (I2C pull-up)
#define PIN_I2C_SCL        0    // GPIO0 (D3) - Boot HIGH (I2C pull-up)
#define I2C_BEGIN()        Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL)

// Buzzer & Status LED
#define PIN_BUZZER         14   // GPIO14 (D5)
#define PIN_LED_ALARM      16   // GPIO16 (D0) - Onboard LED (active LOW)

// HX711 Load Cell ADC
#define PIN_HX711_SCK      13   // GPIO13 (D7)
#define PIN_HX711_DT_L     12   // GPIO12 (D6)
#if USE_DUAL_HX711
  #define PIN_HX711_DT_R   4    // GPIO4  (D2)
  #define PIN_US_TRIG      15   // GPIO15 (D8) - Needs 10k pulldown to GND
  #define PIN_ACK_BTN      A0   // Analog pin: wire 3.3V -> btn -> A0 with 10k pulldown
  #define ACK_BTN_IS_ANALOG 1
#else
  #define PIN_US_TRIG      4    // GPIO4  (D2)
  #define PIN_ACK_BTN      15   // GPIO15 (D8) - Active HIGH btn to 3.3V + 10k pulldown to GND
  #define ACK_BTN_IS_ANALOG 0
#endif

// HC-SR04 Ultrasonic Sensor (Power VCC from 5V Vin; use 1k/2k divider on ECHO -> 3.3V!)
#define PIN_US_ECHO        5    // GPIO5  (D1)

// Ack button wiring: ESP board uses an external 10k pulldown, active HIGH
#define BTN_ACTIVE_HIGH    1
#define BTN_USE_PULLUP     0
#define USE_OLED           0

// 1 = this ESP8266 is the WiFi gateway only. It listens on the I2C bus as a
//     slave (address ESP_I2C_ADDR), rebuilds the telemetry frame the Nano
//     pushes, and never polls a sensor itself - the Nano keeps the single
//     master role on that bus. SW66 must be ON.
// 0 = the ESP reads the sensors on its own pins (single-board build).
#define USE_NANO_LINK      1

#else   // ---------------- Arduino Nano on the IERG4230 project board ----------
// The I/O header beside the Nano is 10 rows x 4 pins. Every row is
//     [ DAT ] [ 5V ] [ GND ] [ 3V3 ]
// and the DAT pin of the row is the Nano pin printed next to it:
//     NA0 NA1 NA2 NA3 NA6 NA7 ND3 ND4 ND5 ND6
// NA4/NA5 are A4/A5, i.e. the hardware I2C pins (SDA/SCL) brought out on the
// white "I2C" 2510 connectors, and they reach the ESP8266 through SW66.
// NA6/NA7 are ANALOG-INPUT-ONLY: fine for a DOUT input, never for an output.
#define PIN_I2C_SDA        A4      // NA4 - fixed by the board (shared with ESP)
#define PIN_I2C_SCL        A5      // NA5
#define I2C_BEGIN()        Wire.begin()     // AVR core takes no pin arguments

// Two analog 3-axis accelerometers use all six ADC-capable rows.
#if USE_ANALOG_ACCEL
  #define PIN_ACC1_X       A0      // NA0
  #define PIN_ACC1_Y       A1      // NA1
  #define PIN_ACC1_Z       A2      // NA2
  #define PIN_ACC2_X       A3      // NA3
  #define PIN_ACC2_Y       A6      // NA6
  #define PIN_ACC2_Z       A7      // NA7
  // Workaround: sensor #2 Z on NA7 is dead (reads ~0 V). Use sensor #1's
  // Z signal (NA2) for both modules, assuming the two Z axes are the same.
  // Set to 0 after repairing the NA7/Z wire to use each module's own Z.
  #define ACCEL_SHARE_Z    1
#endif

#define PIN_HX711_SCK      4       // ND4 (bench HX711 SCK - verified by probe)
#define PIN_HX711_DT_L     3       // ND3 (bench HX711 DT - verified by probe)
#if USE_DUAL_HX711
  #define PIN_HX711_DT_R   5       // ND5 (second HX711 board DT)
#endif
#if USE_ULTRASONIC
  #define PIN_US_TRIG      A2      // NA2 (only when the HC-SR04 is fitted)
  #define PIN_US_ECHO      A3      // NA3
#endif
#define PIN_BUZZER         6       // ND6 - also drives LED3 on the board
#define PIN_LED_ALARM      6       // same pin: Buzzer drops the LED mirror
                                   // when both macros are equal (see Buzzer.cpp)
#define PIN_ACK_BTN        2       // ND2 - on-board switch SW11, no wiring
#define ACK_BTN_IS_ANALOG  0
#define BTN_ACTIVE_HIGH    0       // the on-board switch pulls the pin to GND
#define BTN_USE_PULLUP     1
// The 128x64 framebuffer is malloc'd at begin() and costs 1 KB of the Nano's
// 2 KB RAM (static usage is already ~800 B). If the board resets or hangs,
// set this to 0: the OLED stays blank, Serial + buzzer + LED keep working.
#define USE_OLED           0       // no OLED on this bench; frees the 1 KB framebuffer
#endif  // BOARD_HAS_NETWORK

// OLED Display
#define OLED_WIDTH         128
#define OLED_HEIGHT        64
#define OLED_I2C_ADDR      0x3C

// ===================== WIFI & LADDER IDENTITY =====================
// Security build: credentials are not stored in this source file.
// SecuritySecrets.h is local and is excluded by this folder's .gitignore.
#include "SecuritySecrets.h"
#define WIFI_STA_SSID      SECURITY_STA_SSID
#define WIFI_STA_PASS      SECURITY_STA_PASS
#define WIFI_CONNECT_TIMEOUT_MS 10000UL

// Fallback SoftAP if router is unavailable during demo
#define WIFI_AP_SSID       SECURITY_AP_SSID
#define WIFI_AP_PASS       SECURITY_AP_PASS

// Assigned GPS / Zone Coordinates (Cannot be derived from 3-axis accelerometer)
#define LADDER_ID          "LADDER-01"
#define LADDER_LAT         22.4196f   // e.g., CUHK campus demo coordinates
#define LADDER_LNG         114.2068f

// ===================== NANO -> ESP LINK (I2C) =====================
// The Nano is the I2C master and pushes a fixed 26-byte packet; the ESP8266
// listens as a slave. SW66 on the project board must be ON (down position):
// UP physically disconnects SDA/SCL between the two boards.
#define ESP_I2C_ADDR       0x42
#define NANO_LINK_TIMEOUT_MS 3000UL   // 6 missed 500 ms frames = link down

// ===================== CALIBRATION & THRESHOLDS =====================
// Weight (in grams for scale-model demo; adjust for full-size load cells)
#define HX711_SCALE_LEFT   321.44f    // Ch A, Gain 128
#if USE_DUAL_HX711
  #define HX711_SCALE_RIGHT 321.44f   // 2nd HX711 Ch A, Gain 128
#else
  #define HX711_SCALE_RIGHT 80.36f    // Ch B, Gain 32 (~1/4 of Gain 128)
#endif

#define WEIGHT_MAX_TOTAL_G     5000.0f  // Overload threshold (5 kg demo; set to 150000.0f for 150 kg)
#define WEIGHT_MIN_ACTIVE_G    50.0f    // Ignore noise below 50 g when checking L/R balance
#define WEIGHT_UNBAL_RATIO     0.30f    // 30% difference between L & R triggers unbalance
#define WEIGHT_UNBAL_MIN_DIFF_G 100.0f  // Minimum absolute L-R difference (g)

// Tilt & Height
#define TILT_UNBALANCE_DEG     8.0f     // Left-Right rail tilt threshold (degrees)
#define MOTION_UNBALANCE_G     0.30f    // Sudden 3-axis vector change from either accel flags TILT UNBALANCE
#define MOTION_UNBALANCE_HOLD_MS 1500UL // Hold long enough for the 500 ms Nano->ESP frame + event log
#define US_TIMEOUT_US          23520UL  // ~400 cm max range
#define US_POLL_INTERVAL_MS    250UL    // >200 ms recommended by HC-SR04 datasheet
#define HEIGHT_DROP_FALL_CM    35.0f    // Sudden drop threshold assisting fall confirmation

// Fall Detection (LIS3DSH @ +/- 8g)
#define FALL_FREEFALL_G        0.45f    // Magnitude below 0.45g indicates free-fall
#define FALL_FREEFALL_MIN_MS   40UL     // Must stay in free-fall >= 40 ms
#define FALL_IMPACT_G          2.20f    // Impact spike > 2.2g
#define FALL_WINDOW_MS         900UL    // Impact/tilt window after free-fall starts
#define FALL_SEVERE_TILT_DEG   50.0f    // Severe tilt angle change

// ===================== FILESYSTEM =====================
// 0 = LittleFS  (bundled with esp8266 core >= 2.6, recommended)
// 1 = SPIFFS    (the "generic" legacy filesystem, deprecated but present
//                on every esp8266 core - no separate library needed)
#ifndef USE_SPIFFS
  #define USE_SPIFFS 1
#endif

// Alarm & Escalation
#define ACK_ESCALATE_MS        15000UL  // Unacknowledged time before escalating to Web App (15s for demo)
#define BTN_LONG_PRESS_MS      2500UL   // Hold Ack button 2.5s to Tare scale

#endif
