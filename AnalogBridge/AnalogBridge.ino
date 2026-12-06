/*
 * AnalogBridge - SmartLadder telemetry for the wiring on the bench:
 *
 *   accel #1  X=NA0(A0)  Y=NA1(A1)  Z=NA2(A2)
 *   accel #2  X=NA3(A3)  Y=NA6(A6)  Z=NA7(A7)
 *   HC-SR04   TRIG=ND3(D3)  ECHO=ND4(D4)
 *   Buzzer    ND7(D7)
 *
 * Prints the line tools/pc_server/ladder_server.py parses:
 *   L:0.0g R:0.0g Tilt:1.8d H:143.0cm |a|:1.01g Alm:OK link:0
 *
 * Everything is measured RELATIVE to the pose at power-on: at boot the rig is
 * assumed to be standing correctly, so tilt reads 0.0 deg and |a| reads 1.00 g.
 * That makes the numbers independent of each module's exact 0 g voltage and
 * sensitivity, which are unknown and differ between modules.
 *
 * ! ND7 also drives on-board switch SW12. Pressing SW12 while D7 is HIGH
 *   shorts the pin to GND; move the buzzer to ND5/ND6 if that matters.
 */

#include <Arduino.h>

// ---------------- wiring ----------------
#define PIN_A1X        A0
#define PIN_A1Y        A1
#define PIN_A1Z        A2
#define PIN_A2X        A3
#define PIN_A2Y        A6
#define PIN_A2Z        A7

#define PIN_US_TRIG    3      // ND3 (also lights LED1)
#define PIN_US_ECHO    4      // ND4
#define PIN_BUZZER     7      // ND7 (shared with SW12)

// ---------------- behaviour ----------------
#define TILT_LIMIT_DEG 8.0f
#define PRINT_MS       500UL
#define US_PERIOD_MS   250UL
#define US_TIMEOUT_US  23520UL     // ~400 cm
#define FILTER_ALPHA   0.25f

static float rest1[3], rest2[3];        // raw vector at power-on
static float cur1[3],  cur2[3];         // filtered raw vector now
static float magRest1 = 1.0f, magRest2 = 1.0f;

static unsigned long lastPrint = 0;
static unsigned long lastUs = 0;
static float heightCm = -1.0f;
static bool buzzerOn = false;

static void sample(const uint8_t *pins, float *v) {
  for (uint8_t i = 0; i < 3; i++) {
    float raw = (float)analogRead(pins[i]);
    v[i] += FILTER_ALPHA * (raw - v[i]);
  }
}

static float norm3(const float *v) {
  return sqrtf(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
}

static float wrap180(float a) {
  while (a > 180.0f) a -= 360.0f;
  while (a < -180.0f) a += 360.0f;
  return a;
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println(F("=== AnalogBridge: 2x analog accel + HC-SR04 + buzzer ==="));

  pinMode(PIN_US_TRIG, OUTPUT);
  digitalWrite(PIN_US_TRIG, LOW);
  pinMode(PIN_US_ECHO, INPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  const uint8_t p1[3] = {PIN_A1X, PIN_A1Y, PIN_A1Z};
  const uint8_t p2[3] = {PIN_A2X, PIN_A2Y, PIN_A2Z};
  for (uint8_t i = 0; i < 3; i++) { rest1[i] = 0; rest2[i] = 0; }
  for (uint16_t n = 0; n < 60; n++) {       // settle the filters
    sample(p1, rest1);
    sample(p2, rest2);
    delay(10);
  }
  magRest1 = norm3(rest1);
  magRest2 = norm3(rest2);
  for (uint8_t i = 0; i < 3; i++) { cur1[i] = rest1[i]; cur2[i] = rest2[i]; }

  Serial.print(F("boot pose #1: ")); Serial.print(rest1[0], 0); Serial.print(' ');
  Serial.print(rest1[1], 0); Serial.print(' '); Serial.print(rest1[2], 0);
  Serial.print(F("   #2: ")); Serial.print(rest2[0], 0); Serial.print(' ');
  Serial.print(rest2[1], 0); Serial.print(' '); Serial.println(rest2[2], 0);
  Serial.println(F("reference stored - tilt reads 0.0 deg, |a| reads 1.00 g"));
}

void loop() {
  const uint8_t p1[3] = {PIN_A1X, PIN_A1Y, PIN_A1Z};
  const uint8_t p2[3] = {PIN_A2X, PIN_A2Y, PIN_A2Z};
  sample(p1, cur1);
  sample(p2, cur2);

  // roll of each sensor relative to the stored boot pose (deg)
  float roll1 = wrap180((atan2f(cur1[1], cur1[2]) - atan2f(rest1[1], rest1[2])) * 57.29578f);
  float roll2 = wrap180((atan2f(cur2[1], cur2[2]) - atan2f(rest2[1], rest2[2])) * 57.29578f);

  float m1 = norm3(cur1) / magRest1;    // 1.00 at rest
  float m2 = norm3(cur2) / magRest2;

  // a channel that reads far from 1 g is unplugged or dead -> use the other
  bool live1 = (m1 > 0.5f && m1 < 2.5f);
  bool live2 = (m2 > 0.5f && m2 < 2.5f);

  float tilt = (live1 && live2) ? wrap180(roll1 - roll2)   // rails out of parallel
                                : (live1 ? roll1 : 0.0f);  // single-sensor lean
  float mag  = live1 ? m1 : m2;

  if (millis() - lastUs >= US_PERIOD_MS) {
    lastUs = millis();
    digitalWrite(PIN_US_TRIG, LOW);  delayMicroseconds(2);
    digitalWrite(PIN_US_TRIG, HIGH); delayMicroseconds(10);
    digitalWrite(PIN_US_TRIG, LOW);
    unsigned long us = pulseIn(PIN_US_ECHO, HIGH, US_TIMEOUT_US);
    heightCm = us ? (float)us / 58.0f : -1.0f;
  }

  bool tiltAlarm = fabsf(tilt) > TILT_LIMIT_DEG;

  static unsigned long lastBeep = 0;
  if (tiltAlarm) {
    if (millis() - lastBeep >= (buzzerOn ? 200UL : 600UL)) {
      lastBeep = millis();
      buzzerOn = !buzzerOn;
      if (buzzerOn) tone(PIN_BUZZER, 880); else noTone(PIN_BUZZER);
    }
  } else if (buzzerOn) {
    noTone(PIN_BUZZER);
    digitalWrite(PIN_BUZZER, LOW);
    buzzerOn = false;
  }

  if (millis() - lastPrint >= PRINT_MS) {
    lastPrint = millis();
    Serial.print(F("L:"));       Serial.print(0.0f, 1);
    Serial.print(F("g R:"));     Serial.print(0.0f, 1);
    Serial.print(F("g Tilt:"));  Serial.print(tilt, 1);
    Serial.print(F("d H:"));
    if (heightCm > 0.0f) { Serial.print(heightCm, 1); Serial.print(F("cm")); }
    else                 { Serial.print(F("--cm")); }
    Serial.print(F(" |a|:"));    Serial.print(mag, 2);
    Serial.print(F("g Alm:"));   Serial.print(tiltAlarm ? F("TILT UNBALANCE") : F("OK"));
    Serial.print(F(" link:0"));
    if (!live1) Serial.print(F("  [#1 DEAD]"));
    if (!live2) Serial.print(F("  [#2 DEAD]"));
    Serial.println();
  }
}
