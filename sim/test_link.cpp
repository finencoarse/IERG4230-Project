// Host-side test of the real LinkPacket.h: layout, endianness and the
// encode path that SmartLadder.ino uses in pushToEsp().
// Build:  g++ -std=c++11 -I stub -I .. test_link.cpp -o test_link
#include <cstdio>
#include <cstring>
#include <cstddef>
#include "LinkPacket.h"

static int fails = 0;
#define CHECK(cond) do { if (!(cond)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); fails++; } } while (0)

int main() {
  // ---- 1. the wire format is exactly what both sketches assume ----
  CHECK(sizeof(LinkPacket) == 26);
  CHECK(offsetof(LinkPacket, magic)     == 0);
  CHECK(offsetof(LinkPacket, version)   == 1);
  CHECK(offsetof(LinkPacket, seq)       == 2);
  CHECK(offsetof(LinkPacket, weightL)   == 4);
  CHECK(offsetof(LinkPacket, weightR)   == 6);
  CHECK(offsetof(LinkPacket, tiltDeg10) == 8);
  CHECK(offsetof(LinkPacket, heightCm)  == 10);
  CHECK(offsetof(LinkPacket, accelG100) == 12);
  CHECK(offsetof(LinkPacket, flags)     == 14);
  CHECK(offsetof(LinkPacket, alarm)     == 15);
  CHECK(offsetof(LinkPacket, uptimeS)   == 16);
  CHECK(offsetof(LinkPacket, roll1Deg10) == 18);
  CHECK(offsetof(LinkPacket, pitch1Deg10) == 20);
  CHECK(offsetof(LinkPacket, roll2Deg10) == 22);
  CHECK(offsetof(LinkPacket, pitch2Deg10) == 24);

  // ---- 2. encode like the Nano does ----
  LinkPacket p;
  memset(&p, 0, sizeof(p));
  p.magic     = LINK_MAGIC;
  p.version   = LINK_VERSION;
  p.seq       = 0x1234;
  p.weightL   = 1234;
  p.weightR   = -5;          // must survive the int16 cast
  p.tiltDeg10 = -87;         // -8.7 deg
  p.heightCm  = 286;
  p.accelG100 = 101;
  p.flags     = LINK_F_FALL | LINK_F_HEIGHT_OK | LINK_F_IMU_OK | LINK_F_IMU1_OK | LINK_F_IMU2_OK;
  p.alarm     = 6;           // ALM_FALL_DETECTED
  p.uptimeS   = 4242;
  p.roll1Deg10 = -12;        // -1.2 deg
  p.pitch1Deg10 = 34;
  p.roll2Deg10 = 56;
  p.pitch2Deg10 = -78;

  uint8_t wire[26];
  memcpy(wire, &p, sizeof(p));

  // little endian: low byte first
  CHECK(wire[0] == 0xA5);            // magic
  CHECK(wire[1] == 2);               // version 2: per-sensor angles
  CHECK(wire[2] == 0x34 && wire[3] == 0x12);
  CHECK(wire[4] == (uint8_t)(1234 & 0xFF));
  CHECK(wire[6] == (uint8_t)((uint16_t)-5 & 0xFF));
  CHECK(wire[8] == (uint8_t)((uint16_t)-87 & 0xFF));
  CHECK(wire[14] == (LINK_F_FALL | LINK_F_HEIGHT_OK | LINK_F_IMU_OK | LINK_F_IMU1_OK | LINK_F_IMU2_OK));
  CHECK(wire[15] == 6);
  CHECK(wire[16] == (uint8_t)(4242 & 0xFF));
  CHECK(wire[18] == (uint8_t)((uint16_t)-12 & 0xFF));
  CHECK(wire[20] == 34);
  CHECK(wire[22] == 56);
  CHECK(wire[24] == (uint8_t)((uint16_t)-78 & 0xFF));

  // ---- 3. decode back the way applyLinkPacket() reads it ----
  LinkPacket q;
  memcpy(&q, wire, sizeof(q));
  CHECK(q.magic == LINK_MAGIC && q.version == LINK_VERSION);
  CHECK(q.seq == 0x1234);
  CHECK(q.weightL == 1234);
  CHECK(q.weightR == -5);
  CHECK(q.tiltDeg10 == -87);
  CHECK(q.heightCm == 286);
  CHECK(q.accelG100 == 101);
  CHECK((q.flags & LINK_F_FALL) != 0);
  CHECK((q.flags & LINK_F_TILT_UNBAL) == 0);
  CHECK(q.alarm == 6);
  CHECK(q.uptimeS == 4242);
  CHECK(q.roll1Deg10 == -12);
  CHECK(q.pitch1Deg10 == 34);
  CHECK(q.roll2Deg10 == 56);
  CHECK(q.pitch2Deg10 == -78);

  // ---- 4. the "-1 = no echo" convention survives ----
  p.heightCm = -1;
  memcpy(wire, &p, sizeof(p));
  memcpy(&q, wire, sizeof(q));
  CHECK(q.heightCm < 0);

  printf(fails ? "test_link: %d FAILURES\n" : "test_link: all checks passed (26-byte frame OK)\n", fails);
  return fails ? 1 : 0;
}
