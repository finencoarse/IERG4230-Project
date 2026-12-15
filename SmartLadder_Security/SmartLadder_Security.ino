/*
 * Smart Ladder IoT Firmware
 *
 *   Arduino Nano   : owns the sensors + OLED + buzzer + ACK button and
 *                    pushes one 26-byte frame every 500 ms over I2C.
 *   ESP8266-12E/F  : WiFi + web dashboard + flash event log. With
 *                    USE_NANO_LINK=1 it is the I2C SLAVE at 0x42 and reads
 *                    no sensor of its own; with 0 it reads them itself.
 *
 * Combines: HX711 Load Cells, LIS3DSH Accelerometer, HC-SR04 Ultrasonic,
 *           SSD1306 OLED, Buzzer, Ack Button.
 */

#include <Wire.h>
#include "Config.h"
#include "Buzzer.h"
#include "LadderSensors.h"
#include "AlarmManager.h"

#include "LinkPacket.h"

#if BOARD_HAS_NETWORK
  #include "DataLogger.h"
  #include "LadderWeb.h"
#endif

#if BOARD_HAS_NETWORK && USE_NANO_LINK
// The Nano pushes one 26-byte frame every LINK_PUSH_MS. onReceive() runs in
// the Wire ISR, so it only copies bytes; the decode happens in loop().
static volatile uint8_t linkBuf[sizeof(LinkPacket)];
static volatile bool    linkReady = false;

static void IRAM_ATTR onLinkReceive(int count) {
  if (count != (int)sizeof(LinkPacket)) {        // truncated or foreign write
    while (Wire.available()) (void)Wire.read();
    return;
  }
  for (uint8_t i = 0; i < sizeof(LinkPacket); i++) {
    linkBuf[i] = (uint8_t)Wire.read();
  }
  linkReady = true;
}
#endif

Buzzer buzzer(PIN_BUZZER, PIN_LED_ALARM);
LadderSensors sensors;
AlarmManager alarms(buzzer);

#if BOARD_HAS_NETWORK
DataLogger history;
LadderWeb webApp(sensors, alarms, history);
#else
uint16_t      linkSeq = 0;
unsigned long lastPushMs = 0;
uint8_t       lastLinkErr = 0;
static void pushToEsp(const SensorTelemetry &t);
#endif

unsigned long lastLogMs = 0;

static void printAccelAngles(const SensorTelemetry &t) {
  Serial.print(F(" A1:"));
  if (t.imu1Ok) {
    Serial.print(t.roll1Deg, 1); Serial.print(','); Serial.print(t.pitch1Deg, 1);
  } else {
    Serial.print(F("--,--"));
  }
  Serial.print(F(" A2:"));
  if (t.imu2Ok) {
    Serial.print(t.roll2Deg, 1); Serial.print(','); Serial.print(t.pitch2Deg, 1);
  } else {
    Serial.print(F("--,--"));
  }
}

void setup() {
  Serial.begin(115200);
  delay(200);
#if BOARD_HAS_NETWORK
  Serial.println(F("\n=== Smart Ladder (ESP8266: sensors + WiFi + web) ==="));
#else
  Serial.println(F("\n=== Smart Ladder (Nano: sensors -> ESP over I2C) ==="));
#endif

  // Initialize I2C. On the ESP8266 the pins are configurable;
  // on the AVR core Wire.begin() takes no arguments (100 kHz fixed).
#if BOARD_HAS_NETWORK && USE_NANO_LINK
  // Gateway: the ESP is the SLAVE at ESP_I2C_ADDR. The Nano is the only
  // master on this bus, so the ESP must not poll the shared sensors.
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL, ESP_I2C_ADDR);
  Wire.setClockStretchLimit(2000);      // tolerate a busy Nano
  Wire.onReceive(onLinkReceive);
  Serial.println(F("[LINK] I2C slave 0x42 ready, waiting for the Nano"));
#else
  I2C_BEGIN();
  #if BOARD_HAS_NETWORK
    Wire.setClock(400000);
  #endif
#endif

  alarms.begin();
#if BOARD_HAS_NETWORK && USE_NANO_LINK
  // sensors.begin() is deliberately skipped: no local HX711/IMU/US here.
#else
  sensors.begin();
#endif

#if BOARD_HAS_NETWORK
  history.begin();              // mount filesystem + start NTP
  webApp.begin();
#endif

  buzzer.setPattern(PATTERN_ACK_CHIRP);
  Serial.println(F("System Ready."));
}

void loop() {
#if BOARD_HAS_NETWORK && USE_NANO_LINK
  // Take the newest frame, if the ISR buffered one.
  if (linkReady) {
    LinkPacket p;
    noInterrupts();
    memcpy(&p, (const void *)linkBuf, sizeof(LinkPacket));
    linkReady = false;
    interrupts();
    sensors.applyLinkPacket(p);
  }
#else
  sensors.update();
#endif

  const SensorTelemetry &t = sensors.getTelemetry();

#if BOARD_HAS_NETWORK
  alarms.update(t, webApp.isGasHazard(), webApp.isPeerAlert(), webApp.getIpString().c_str());
#else
  alarms.update(t, false, false, "");   // no gas sensor / peers on this board
#endif

  if (alarms.getState().tareRequested) {
#if !(BOARD_HAS_NETWORK && USE_NANO_LINK)
    sensors.tareWeights();      // no local scale in gateway mode
#endif
    sensors.clearFallLatch();
  }

#if BOARD_HAS_NETWORK
  webApp.update();

  // Persist an event whenever the alarm state changes
  const AlarmState &st = alarms.getState();
  LogEvent ev;
  ev.up        = millis();
  ev.epoch     = history.nowEpoch();
  strncpy(ev.code, alarms.getCodeString(), sizeof(ev.code) - 1);
  ev.code[sizeof(ev.code) - 1] = '\0';
  ev.totalG    = t.weightTotalG;
  ev.tiltDeg   = t.tiltDeg;
  ev.heightCm  = t.heightValid ? t.heightCm : -1.0f;
  ev.fall      = t.fallDetected;
  ev.escalated = st.escalated;
  ev.acked     = st.acknowledged;
  history.update(ev);           // edge-triggered, no flash wear in steady state
#else
  pushToEsp(t);
#endif

  // Serial telemetry debug every 1 second
  if (millis() - lastLogMs >= 1000UL) {
    lastLogMs = millis();
#if BOARD_HAS_NETWORK
    Serial.printf("L:%.1fg R:%.1fg Tilt:%.1fd H:%.1fcm |a|:%.2fg Alm:%s",
                  t.weightLeftG, t.weightRightG, t.tiltDeg,
                  t.heightValid ? t.heightCm : -1.0f,
                  t.accelMagG, alarms.getCodeString());
  #if USE_NANO_LINK
    Serial.printf(" link:%s seq:%u", sensors.linkAlive() ? "UP" : "DOWN",
                  (unsigned)sensors.linkSeq());
  #endif
    printAccelAngles(t);
    Serial.println();
#else
    Serial.print(F("L:"));    Serial.print(t.weightLeftG, 1);
    Serial.print(F("g R:"));  Serial.print(t.weightRightG, 1);
    Serial.print(F("g Tilt:")); Serial.print(t.tiltDeg, 1);
    Serial.print(F("d H:"));
    if (t.heightValid) Serial.print(t.heightCm, 1); else Serial.print(F("--"));
    Serial.print(F("cm |a|:")); Serial.print(t.accelMagG, 2);
    Serial.print(F("g Alm:")); Serial.print(alarms.getCodeString());
    Serial.print(F(" link:")); Serial.print(lastLinkErr);
    printAccelAngles(t);
    Serial.println();
#endif
  }

  yield();
}

#if !BOARD_HAS_NETWORK
// ---------------------------------------------------------------------
//  Nano -> ESP8266: pack the telemetry into 26 bytes and push it over I2C.
//  endTransmission() returns 0 when the ESP acknowledged, 2 when nobody is
//  listening yet (ESP not flashed / SW66 open) - the Nano keeps running.
// ---------------------------------------------------------------------
static void pushToEsp(const SensorTelemetry &t) {
  if (millis() - lastPushMs < LINK_PUSH_MS) return;
  lastPushMs = millis();

  LinkPacket p;
  p.magic     = LINK_MAGIC;
  p.version   = LINK_VERSION;
  p.seq       = linkSeq++;
  p.weightL   = (int16_t)t.weightLeftG;
  p.weightR   = (int16_t)t.weightRightG;
  p.tiltDeg10 = (int16_t)(t.tiltDeg * 10.0f);
  p.heightCm  = t.heightValid ? (int16_t)t.heightCm : -1;
  p.accelG100 = (uint16_t)(t.accelMagG * 100.0f);
  p.roll1Deg10  = (int16_t)(t.roll1Deg * 10.0f);
  p.pitch1Deg10 = (int16_t)(t.pitch1Deg * 10.0f);
  p.roll2Deg10  = (int16_t)(t.roll2Deg * 10.0f);
  p.pitch2Deg10 = (int16_t)(t.pitch2Deg * 10.0f);
  p.flags     = (t.fallDetected        ? LINK_F_FALL       : 0)
              | (t.heightTiltUnbalance ? LINK_F_TILT_UNBAL : 0)
              | (t.weightUnbalance     ? LINK_F_WT_UNBAL   : 0)
              | (t.weightOverload      ? LINK_F_OVERLOAD   : 0)
              | (t.heightValid         ? LINK_F_HEIGHT_OK  : 0)
              | (t.imuOk               ? LINK_F_IMU_OK     : 0)
              | (t.imu1Ok              ? LINK_F_IMU1_OK    : 0)
              | (t.imu2Ok              ? LINK_F_IMU2_OK    : 0);
  p.alarm     = (uint8_t)alarms.getState().code;
  p.uptimeS   = (uint16_t)(millis() / 1000UL);

  Wire.beginTransmission(ESP_I2C_ADDR);
  Wire.write((const uint8_t *)&p, sizeof(p));
  lastLinkErr = Wire.endTransmission();
}
#endif
