#include <Wire.h>

#define PIN_HX711_SCK   A0
#define PIN_HX711_DOUT  A1
#define PIN_US_TRIG     A2
#define PIN_US_ECHO     A3

#define IMU_ADDR_A      0x1D    // LIS3DSH with SEL tied high
#define IMU_ADDR_B      0x1E    // LIS3DSH with SEL tied low

#define HX_SCALE        321.44f // counts per gram - calibrate later
#define US_TIMEOUT_US   23520UL

long hxOffset = 0;
bool hxOk = false, imuAOk = false, imuBOk = false;

bool i2cWrite(uint8_t addr, uint8_t reg, uint8_t val) {
  Wire.beginTransmission(addr);
  Wire.write(reg); Wire.write(val);
  return Wire.endTransmission() == 0;
}

bool i2cRead(uint8_t addr, uint8_t reg, uint8_t *buf, uint8_t n) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(addr, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}

void i2cScan() {
  Serial.print(F("i2c scan:"));
  uint8_t found = 0;
  for (uint8_t a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.print(F(" 0x"));
      if (a < 16) Serial.print('0');
      Serial.print(a, HEX);
      found++;
    }
  }
  if (!found) Serial.print(F(" nothing (no pull-ups? no power?)"));
  Serial.println();
}

bool imuBegin(uint8_t addr) {
  uint8_t id = 0;
  if (!i2cRead(addr, 0x0F, &id, 1)) return false;
  if (id != 0x3F) return false;
  i2cWrite(addr, 0x20, 0x6F);
  i2cWrite(addr, 0x24, 0x58);
  i2cWrite(addr, 0x25, 0x10);
  return true;
}

bool imuRead(uint8_t addr, int16_t *x, int16_t *y, int16_t *z) {
  uint8_t b[6];
  if (!i2cRead(addr, 0x28 | 0x80, b, 6)) return false;
  *x = (int16_t)((b[1] << 8) | b[0]);
  *y = (int16_t)((b[3] << 8) | b[2]);
  *z = (int16_t)((b[5] << 8) | b[4]);
  return true;
}

float tiltOf(int16_t x, int16_t y, int16_t z) {
  float gx = x * 0.00024f, gy = y * 0.00024f, gz = z * 0.00024f;
  return atan2f(gy, sqrtf(gx * gx + gz * gz)) * 57.29578f;
}

long hxRead() {
  unsigned long t0 = millis();
  while (digitalRead(PIN_HX711_DOUT) == HIGH) {
    if (millis() - t0 > 400UL) return 0;
  }
  long v = 0;
  noInterrupts();
  for (uint8_t i = 0; i < 24; i++) {
    digitalWrite(PIN_HX711_SCK, HIGH);
    delayMicroseconds(1);
    v = (v << 1) | (digitalRead(PIN_HX711_DOUT) ? 1 : 0);
    digitalWrite(PIN_HX711_SCK, LOW);
    delayMicroseconds(1);
  }
  digitalWrite(PIN_HX711_SCK, HIGH);
  delayMicroseconds(1);
  digitalWrite(PIN_HX711_SCK, LOW);
  delayMicroseconds(1);
  interrupts();
  if (v & 0x800000L) v -= 0x1000000L;
  return v;
}

float hxGrams() {
  long raw = hxRead();
  return (float)(raw - hxOffset) / HX_SCALE;
}

float usCm() {
  digitalWrite(PIN_US_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_US_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_US_TRIG, LOW);
  unsigned long d = pulseIn(PIN_US_ECHO, HIGH, US_TIMEOUT_US);
  if (d == 0) return -1.0f;
  return (d / 2.0f) / 29.1f;
}

int freeRam() {
  extern int __heap_start, *__brkval;
  int v;
  return (int)&v - (__brkval == 0 ? (int)&__heap_start : (int)__brkval);
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println(F("\n=== MINI TEST: 1x HX711, 2x LIS3DSH, 1x HC-SR04 ==="));

  pinMode(PIN_US_TRIG, OUTPUT);
  digitalWrite(PIN_US_TRIG, LOW);
  pinMode(PIN_US_ECHO, INPUT);
  pinMode(PIN_HX711_SCK, OUTPUT);
  pinMode(PIN_HX711_DOUT, INPUT);
  digitalWrite(PIN_HX711_SCK, LOW);

  Wire.begin();
  Wire.setClock(400000);
  i2cScan();

  imuAOk = imuBegin(IMU_ADDR_A);
  imuBOk = imuBegin(IMU_ADDR_B);
  Serial.print(F("IMU @0x1D: ")); Serial.println(imuAOk ? F("ok") : F("NOT FOUND"));
  Serial.print(F("IMU @0x1E: ")); Serial.println(imuBOk ? F("ok") : F("NOT FOUND"));

  long raw = hxRead();
  hxOk = (raw != 0);
  Serial.print(F("HX711: ")); Serial.println(hxOk ? F("ok") : F("NOT READY"));
  if (hxOk) {
    hxOffset = raw;
    Serial.print(F("HX711 tare offset = ")); Serial.println(hxOffset);
  }

  float d = usCm();
  Serial.print(F("ultrasonic: "));
  if (d < 0) Serial.println(F("no echo"));
  else { Serial.print(d, 1); Serial.println(F(" cm")); }

  Serial.print(F("free RAM = "));
  Serial.print(freeRam());
  Serial.println(F(" bytes"));
  Serial.println(F("--- telemetry starts now ---"));
}

void loop() {
  static unsigned long lastMs = 0;
  if (millis() - lastMs < 1000UL) return;
  lastMs = millis();

  float grams = hxGrams();

  int16_t ax = 0, ay = 0, az = 0, bx = 0, by = 0, bz = 0;
  float tiltA = 0, tiltB = 0, magA = 0, magB = 0;
  if (imuAOk && imuRead(IMU_ADDR_A, &ax, &ay, &az)) {
    tiltA = tiltOf(ax, ay, az);
    magA = sqrtf(ax * ax + ay * ay + az * az) * 0.00024f;
  }
  if (imuBOk && imuRead(IMU_ADDR_B, &bx, &by, &bz)) {
    tiltB = tiltOf(bx, by, bz);
    magB = sqrtf(bx * bx + by * by + bz * bz) * 0.00024f;
  }

  float h = usCm();

  Serial.print(F("L:"));    Serial.print(grams, 1);
  Serial.print(F("g R:"));  Serial.print(0.0f, 1);
  Serial.print(F("g Tilt:")); Serial.print(tiltA, 1);
  Serial.print(F("d H:"));
  if (h < 0) Serial.print(F("--")); else Serial.print(h, 1);
  Serial.print(F("cm |a|:")); Serial.print(magA, 2);
  Serial.print(F("g Alm:OK link:0"));
  Serial.println();

  Serial.print(F("# imu2 tilt=")); Serial.print(tiltB, 1);
  Serial.print(F("d |a|="));       Serial.print(magB, 2);
  Serial.print(F("g raw="));       Serial.print(ax); Serial.print(',');
  Serial.print(ay); Serial.print(','); Serial.print(az);
  Serial.print(F(" vbat_free=")); Serial.print(freeRam());
  Serial.println();
}
