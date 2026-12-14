// Runs the REAL applyLinkPacket() from LadderSensors.cpp on the host, with the
// hardware stubbed out. Proves the gateway decode maps the Nano's frame into
// the telemetry the alarm manager and the dashboard consume.
//
// g++ -std=c++11 -I stub -I .. test_link_decode.cpp ../LadderSensors.cpp -o test_link_decode
#include <cstdio>
#include <cstring>
#include <math.h>
#include "Arduino.h"
#include "Wire.h"
#include "LadderSensors.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)
#define NEAR(a, b, eps) (fabsf((a) - (b)) <= (eps))

// ---- stub implementations ----
SerialStub Serial;
TwoWire Wire;
static unsigned long fakeMillis = 1000;
void pinMode(uint8_t, uint8_t) {}
void digitalWrite(uint8_t, uint8_t) {}
int  digitalRead(uint8_t) { return 1; }
void delay(unsigned long) {}
void delayMicroseconds(unsigned int) {}
unsigned long millis(void) { return fakeMillis; }
unsigned long micros(void) { return fakeMillis * 1000UL; }
unsigned long pulseIn(uint8_t, uint8_t, unsigned long) { return 0; }

static LinkPacket makeFrame() {
  LinkPacket p;
  memset(&p, 0, sizeof(p));
  p.magic     = LINK_MAGIC;
  p.version   = LINK_VERSION;
  p.seq       = 77;
  p.weightL   = 812;
  p.weightR   = 188;
  p.tiltDeg10 = -93;                      // -9.3 deg
  p.heightCm  = 143;
  p.accelG100 = 113;                      // 1.13 g
  p.flags     = LINK_F_HEIGHT_OK | LINK_F_IMU_OK | LINK_F_WT_UNBAL | LINK_F_IMU1_OK | LINK_F_IMU2_OK;
  p.alarm     = 1;                        // AlarmCode ALM_WEIGHT_UNBAL
  p.uptimeS   = 300;
  p.roll1Deg10 = -93;
  p.pitch1Deg10 = 25;
  p.roll2Deg10 = 41;
  p.pitch2Deg10 = -17;
  return p;
}

int main() {
  LadderSensors s;

  // ---- 1. a valid frame lands in the telemetry ----
  LinkPacket p = makeFrame();
  CHECK(s.applyLinkPacket(p));
  const SensorTelemetry &t = s.getTelemetry();
  CHECK(NEAR(t.weightLeftG, 812.0f, 0.01f));
  CHECK(NEAR(t.weightRightG, 188.0f, 0.01f));
  CHECK(NEAR(t.weightTotalG, 1000.0f, 0.01f));
  CHECK(NEAR(t.tiltDeg, -9.3f, 0.001f));
  CHECK(t.heightValid == true);
  CHECK(NEAR(t.heightCm, 143.0f, 0.01f));
  CHECK(NEAR(t.accelMagG, 1.13f, 0.001f));
  CHECK(NEAR(t.roll1Deg, -9.3f, 0.001f));
  CHECK(NEAR(t.pitch1Deg, 2.5f, 0.001f));
  CHECK(NEAR(t.roll2Deg, 4.1f, 0.001f));
  CHECK(NEAR(t.pitch2Deg, -1.7f, 0.001f));
  CHECK(t.imuOk == true);
  CHECK(t.imu1Ok == true);
  CHECK(t.imu2Ok == true);
  CHECK(t.weightUnbalance == true);
  CHECK(t.weightOverload == false);
  CHECK(t.heightTiltUnbalance == false);
  CHECK(t.fallDetected == false);
  // 812/188 -> diff 624 of 1000 g = 62.4 %
  CHECK(NEAR(t.weightImbalancePct, 62.4f, 0.05f));

  // ---- 2. the fall flag is latched, ACK clears it ----
  p.flags = LINK_F_FALL | LINK_F_HEIGHT_OK | LINK_F_IMU_OK;
  CHECK(s.applyLinkPacket(p));
  CHECK(t.fallDetected == true);
  p.flags = LINK_F_HEIGHT_OK | LINK_F_IMU_OK;      // Nano cleared it already
  CHECK(s.applyLinkPacket(p));
  CHECK(t.fallDetected == true);                   // gateway keeps the latch
  s.clearFallLatch();
  CHECK(t.fallDetected == false);

  // ---- 3. no echo: height -1 -> 0 cm + valid=false ----
  p.heightCm = -1;
  p.flags    = LINK_F_IMU_OK;
  CHECK(s.applyLinkPacket(p));
  CHECK(t.heightValid == false);
  CHECK(NEAR(t.heightCm, 0.0f, 0.001f));

  // ---- 4. link health ----
  fakeMillis += 500;
  CHECK(s.linkSeq() == 77);
  CHECK(s.linkAlive() == true);
  fakeMillis += NANO_LINK_TIMEOUT_MS + 1;
  CHECK(s.linkAlive() == false);

  // ---- 5. garbage is rejected, telemetry untouched ----
  LinkPacket bad = makeFrame();
  bad.magic = 0x00;
  float before = t.weightLeftG;
  CHECK(!s.applyLinkPacket(bad));
  CHECK(NEAR(t.weightLeftG, before, 0.001f));
  bad = makeFrame();
  bad.version = 99;
  CHECK(!s.applyLinkPacket(bad));

  printf(fails ? "test_link_decode: %d FAILURES\n"
               : "test_link_decode: all checks passed (real applyLinkPacket)\n", fails);
  return fails ? 1 : 0;
}
