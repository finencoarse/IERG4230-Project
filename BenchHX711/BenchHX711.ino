/*
 * AnalogBridge - current SmartLadder bench firmware (Nano only).
 *
 * Devices on the bench:
 *   accel #1  X=NA0/A0  Y=NA1/A1  Z=NA2/A2
 *   accel #2  X=NA3/A3  Y=NA6/A6  Z=NA7/A7
 *   HX711     SCK=ND3/D3  DT=ND4/D4  (one board: Ch A = left, Ch B = right)
 *   buzzer    ND6/D6 (also drives LED3)
 *
 * Removed for this bench: HC-SR04, LIS3DSH I2C IMU, OLED, ESP8266 gateway.
 * The serial line matches tools/pc_server/ladder_server.py:
 *   L:0.0g R:0.0g Tilt:1.8d H:--cm |a|:1.01g Alm:OK link:0
 */

#include <Arduino.h>
#include "Weight.h"

// ---------------- bench wiring ----------------
#define PIN_A1X        A0
#define PIN_A1Y        A1
#define PIN_A1Z        A2
#define PIN_A2X        A3
#define PIN_A2Y        A6
#define PIN_A2Z        A7

#define PIN_HX711_SCK  4      // ND4 (verified)
#define PIN_HX711_DT   3      // ND3 - also LED1 (verified)
#define PIN_BUZZER     6      // ND6 - also LED3, switched from ND7

// ---------------- behaviour ----------------
#define TILT_LIMIT_DEG        8.0f
#define PRINT_MS              500UL
#define FILTER_ALPHA          0.25f

#define HX711_SCALE_LEFT      321.44f   // Ch A, gain 128 (course value)
#define HX711_SCALE_RIGHT     80.36f    // Ch B, gain 32 (~1/4 of gain 128)
#define WEIGHT_MAX_TOTAL_G    5000.0f
#define WEIGHT_MIN_ACTIVE_G   50.0f
#define WEIGHT_UNBAL_RATIO    0.30f
#define WEIGHT_UNBAL_MIN_DIFF_G 100.0f

static float rest1[3], rest2[3];        // raw vector at power-on
static float cur1[3],  cur2[3];         // filtered raw vector now
static float magRest1 = 1.0f, magRest2 = 1.0f;
static bool axesOk1 = true, axesOk2 = true;

static HX711 scale(PIN_HX711_DT, PIN_HX711_SCK, 128);
static long offsetLeft = 0, offsetRight = 0;
static float weightLeftG = 0.0f, weightRightG = 0.0f;
static uint8_t settleDiscardCount = 4;
enum MuxState { MUX_SETTLE_LEFT, MUX_READ_LEFT, MUX_SETTLE_RIGHT, MUX_READ_RIGHT };
static MuxState muxState = MUX_SETTLE_LEFT;

static unsigned long lastPrint = 0;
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

// A channel pinned at 0 or 1023 counts (0 V / 5 V) is not an accelerometer output.
static bool axesAlive(const float *v) {
  for (uint8_t i = 0; i < 3; i++) if (v[i] < 25.0f || v[i] > 1000.0f) return false;
  return true;
}

static float wrap180(float a) {
  while (a > 180.0f) a -= 360.0f;
  while (a < -180.0f) a += 360.0f;
  return a;
}

static void weightTare() {
  Serial.println(F("Taring HX711 (Ch A gain 128, then Ch B gain 32)..."));
  scale.set_gain(128);
  delay(420);
  offsetLeft = scale.read_average(8);
  scale.set_gain(32);
  delay(420);
  offsetRight = scale.read_average(8);
  scale.set_gain_nonblocking(128);
  settleDiscardCount = 4;
  muxState = MUX_SETTLE_LEFT;
  weightLeftG = 0.0f;
  weightRightG = 0.0f;
  Serial.print(F("HX711 offsets: A=")); Serial.print(offsetLeft);
  Serial.print(F(" B=")); Serial.println(offsetRight);
}

static void weightUpdate() {
  if (!scale.is_ready()) return;

  long raw = 0;
  switch (muxState) {
    case MUX_SETTLE_LEFT:
      scale.set_gain_nonblocking(128);
      (void)scale.read();
      if (--settleDiscardCount == 0) muxState = MUX_READ_LEFT;
      break;
    case MUX_READ_LEFT:
      scale.set_gain_nonblocking(32);
      raw = scale.read();
      {
        float g = (float)(raw - offsetLeft) / HX711_SCALE_LEFT;
        weightLeftG = (g < 0.0f) ? 0.0f : g;
      }
      settleDiscardCount = 4;
      muxState = MUX_SETTLE_RIGHT;
      break;
    case MUX_SETTLE_RIGHT:
      scale.set_gain_nonblocking(32);
      (void)scale.read();
      if (--settleDiscardCount == 0) muxState = MUX_READ_RIGHT;
      break;
    case MUX_READ_RIGHT:
      scale.set_gain_nonblocking(128);
      raw = scale.read();
      {
        float g = (float)(raw - offsetRight) / HX711_SCALE_RIGHT;
        weightRightG = (g < 0.0f) ? 0.0f : g;
      }
      settleDiscardCount = 4;
      muxState = MUX_SETTLE_LEFT;
      break;
  }
}

static const char *alarmCode(float tilt, bool live1, bool live2) {
  bool tiltAlarm = (live1 || live2) && (fabsf(tilt) > TILT_LIMIT_DEG);
  float total = weightLeftG + weightRightG;
  float diff = fabsf(weightLeftG - weightRightG);
  bool overload = total > WEIGHT_MAX_TOTAL_G;
  bool weightUnbalance = (total >= WEIGHT_MIN_ACTIVE_G) &&
                         (diff > WEIGHT_UNBAL_MIN_DIFF_G) &&
                         ((diff / total) > WEIGHT_UNBAL_RATIO);
  if (overload) return "OVERLOAD";
  if (tiltAlarm) return "TILT UNBALANCE";
  if (weightUnbalance) return "WT UNBALANCE";
  return "OK";
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println(F("=== AnalogBridge: 2x analog accel + HX711 + buzzer ND6 ==="));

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
  magRest1 = fmaxf(norm3(rest1), 1.0f);
  magRest2 = fmaxf(norm3(rest2), 1.0f);
  axesOk1 = axesAlive(rest1);
  axesOk2 = axesAlive(rest2);
  for (uint8_t i = 0; i < 3; i++) { cur1[i] = rest1[i]; cur2[i] = rest2[i]; }

  Serial.print(F("boot pose #1: ")); Serial.print(rest1[0], 0); Serial.print(' ');
  Serial.print(rest1[1], 0); Serial.print(' '); Serial.print(rest1[2], 0);
  Serial.print(F("   #2: ")); Serial.print(rest2[0], 0); Serial.print(' ');
  Serial.print(rest2[1], 0); Serial.print(' '); Serial.println(rest2[2], 0);
  Serial.println(F("reference stored - tilt reads 0.0 deg, |a| reads 1.00 g"));
  if (!axesOk1) Serial.println(F("[WARN] accel #1 has a channel at 0 V / 5 V - check its wire"));
  if (!axesOk2) Serial.println(F("[WARN] accel #2 has a channel at 0 V / 5 V - check its wire"));

  weightTare();
  Serial.println(F("Ready."));
}

void loop() {
  const uint8_t p1[3] = {PIN_A1X, PIN_A1Y, PIN_A1Z};
  const uint8_t p2[3] = {PIN_A2X, PIN_A2Y, PIN_A2Z};
  sample(p1, cur1);
  sample(p2, cur2);
  weightUpdate();

  // roll of each sensor relative to the stored boot pose (deg)
  float roll1 = wrap180((atan2f(cur1[1], cur1[2]) - atan2f(rest1[1], rest1[2])) * 57.29578f);
  float roll2 = wrap180((atan2f(cur2[1], cur2[2]) - atan2f(rest2[1], rest2[2])) * 57.29578f);

  float m1 = norm3(cur1) / magRest1;    // 1.00 at rest
  float m2 = norm3(cur2) / magRest2;

  // A channel far away from its power-on vector is disconnected or dead.
  bool live1 = axesOk1 && (m1 > 0.5f && m1 < 2.5f);
  bool live2 = axesOk2 && (m2 > 0.5f && m2 < 2.5f);

  float tilt = (live1 && live2) ? wrap180(roll1 - roll2)
                                : (live1 ? roll1 : 0.0f);
  float mag  = live1 ? m1 : (live2 ? m2 : 0.0f);
  const char *alarm = alarmCode(tilt, live1, live2);
  bool alarmActive = (alarm[0] != 'O' || alarm[1] != 'K' || alarm[2] != '\0');

  // Simple 200 ms ON / 600 ms OFF alert on ND6.
  static unsigned long lastBeep = 0;
  if (alarmActive) {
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
    Serial.print(F("L:"));       Serial.print(weightLeftG, 1);
    Serial.print(F("g R:"));     Serial.print(weightRightG, 1);
    Serial.print(F("g Tilt:"));  Serial.print(tilt, 1);
    Serial.print(F("d H:--cm |a|:")); Serial.print(mag, 2);
    Serial.print(F("g Alm:"));   Serial.print(alarm);
    Serial.print(F(" link:0"));
    if (!live1) Serial.print(F("  [#1 DEAD]"));
    if (!live2) Serial.print(F("  [#2 DEAD]"));
    Serial.println();
  }
}
