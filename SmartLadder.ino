/*
 * Smart Ladder IoT Firmware (ESP8266-12E/F)
 * Combines: HX711 Load Cells, LIS3DSH Accelerometer, HC-SR04 Ultrasonic,
 *           SSD1306 OLED, Buzzer, Ack Button, and Embedded Web Application.
 */

#include <Wire.h>
#include "Config.h"
#include "Buzzer.h"
#include "LadderSensors.h"
#include "AlarmManager.h"
#include "LadderWeb.h"

Buzzer buzzer(PIN_BUZZER, PIN_LED_ALARM);
LadderSensors sensors;
AlarmManager alarms(buzzer);
LadderWeb webApp(sensors, alarms);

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