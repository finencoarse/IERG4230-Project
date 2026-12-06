/*
 * IERG4230 SmartLadder - Nano bring-up test (standalone, no SmartLadder code)
 *
 * Answers three questions in one run:
 *   1. Is the I2C bus alive and what is on it?
 *      expect 0x1D (LIS3DSH) and 0x3C (SSD1306 OLED) once both are wired.
 *   2. Which way does SW11 (ND2) read?
 *      press it: if the line goes LOW the config (BTN_ACTIVE_HIGH 0 +
 *      INPUT_PULLUP) is right. If it never changes, SW11 is wired to 3V3
 *      instead of GND - switch BTN_ACTIVE_HIGH to 1 and BTN_USE_PULLUP to 0.
 *   3. What do the four analog pins see?
 *      A0/A1 belong to the HX711, A2/A3 to the HC-SR04, so the numbers only
 *      mean something if those modules are NOT plugged in.
 *
 * Board: IERG4230 Main project board, Arduino Nano, SW1 power switch ON.
 *        SW66 may be either position - this sketch never talks to the ESP.
 */

#include <Wire.h>

static void i2cScan() {
  Serial.println(F("--- I2C scan (SDA=A4, SCL=A5) ---"));
  uint8_t found = 0;
  for (uint8_t a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("  device at 0x"));
      if (a < 16) Serial.print('0');
      Serial.print(a, HEX);
      if (a == 0x1D) Serial.print(F("  <- LIS3DSH"));
      if (a == 0x3C) Serial.print(F("  <- SSD1306 OLED"));
      if (a == 0x42) Serial.print(F("  <- ESP8266 (gateway firmware)"));
      Serial.println();
      found++;
    }
  }
  if (!found) Serial.println(F("  nothing found: check 3V3/GND on the 2510 I2C plug"));
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println(F("SmartLadder Nano bring-up test"));
  Serial.println(F("SW1 must be ON (USB alone does not power the board)"));

  pinMode(2, INPUT_PULLUP);            // SW11 / ND2
  Wire.begin();                        // A4/A5, 100 kHz
  delay(50);
  i2cScan();
}

void loop() {
  // SW11: pressed should read 0 when the switch shorts ND2 to GND
  int sw11 = digitalRead(2);

  Serial.print(F("SW11="));
  Serial.print(sw11);
  Serial.print(F("  A0=")); Serial.print(analogRead(A0));
  Serial.print(F("  A1=")); Serial.print(analogRead(A1));
  Serial.print(F("  A2=")); Serial.print(analogRead(A2));
  Serial.print(F("  A3=")); Serial.print(analogRead(A3));
  Serial.print(F("  A6=")); Serial.print(analogRead(A6));
  Serial.print(F("  A7=")); Serial.println(analogRead(A7));

  delay(500);
}
