/*
 * Smart Ladder IoT Firmware (ESP8266-12E/F)
 * Combines: HX711 Load Cells, LIS3DSH Accelerometer, HC-SR04 Ultrasonic,
 *           SSD1306 OLED, Buzzer, Ack Button, Embedded Web Application,
 *           and a flash-backed Event Log (DataLogger).
 */

#include <Wire.h>
#include "config.h"
#include "Buzzer.h"
#include "LadderSensors.h"
#include "AlarmManager.h"
#include "DataLogger.h"          // NEW
#include "LadderWeb.h"

Buzzer buzzer(PIN_BUZZER, PIN_LED_ALARM);
LadderSensors sensors;
AlarmManager alarms(buzzer);
DataLogger history;              // NEW
LadderWeb webApp(sensors, alarms, history);   // CHANGED: pass history

unsigned long lastLogMs = 0;

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println(F("\n=== Smart Ladder System Starting ==="));

  // Initialize I2C Master on GPIO2 (SDA) and GPIO0 (SCL) at 400 kHz
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  Wire.setClock(400000);

  alarms.begin();
  sensors.begin();
  history.begin();               // NEW: mount LittleFS + start NTP
  webApp.begin();

  buzzer.setPattern(PATTERN_ACK_CHIRP);
  Serial.println(F("System Ready."));
}

void loop() {
  sensors.update();

  const SensorTelemetry &t = sensors.getTelemetry();
  alarms.update(t, webApp.isGasHazard(), webApp.isPeerAlert(), webApp.getIpString());

  if (alarms.getState().tareRequested) {
    sensors.tareWeights();
    sensors.clearFallLatch();
  }

  webApp.update();

  // ---- NEW: persist an event whenever alarm state changes ----
  const AlarmState &st = alarms.getState();
  LogEvent ev;
  ev.up       = millis();
  ev.epoch    = history.nowEpoch();
  strncpy(ev.code, alarms.getCodeString().c_str(), sizeof(ev.code) - 1);
  ev.code[sizeof(ev.code) - 1] = '\0';
  ev.totalG   = t.weightTotalG;
  ev.tiltDeg  = t.tiltDeg;
  ev.heightCm = t.heightValid ? t.heightCm : -1.0f;
  ev.fall     = t.fallDetected;
  ev.escalated = st.escalated;
  ev.acked     = st.acknowledged;
  history.update(ev);            // edge-triggered, no flash wear in steady state

  // Serial telemetry debug every 1 second
  if (millis() - lastLogMs >= 1000UL) {
    lastLogMs = millis();
    Serial.printf("L:%.1fg R:%.1fg Tilt:%.1fd H:%.1fcm |a|:%.2fg Alm:%s\n",
                  t.weightLeftG, t.weightRightG, t.tiltDeg,
                  t.heightValid ? t.heightCm : -1.0f,
                  t.accelMagG, alarms.getCodeString().c_str());
  }

  yield();
}
