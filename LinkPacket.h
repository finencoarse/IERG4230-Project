#ifndef LINK_PACKET_H
#define LINK_PACKET_H

#include <Arduino.h>

// =====================================================================
//  Nano  <->  ESP8266  binary packet (26 bytes, little endian)
//
//  Nano  = I2C master, pushes one packet every ESP_PUSH_MS
//  ESP   = I2C slave at 0x42, decodes it back into SensorTelemetry
//
//  Kept in its own header so both sketches agree on the layout.
//  Changing any field breaks the other side - bump LINK_VERSION too.
// =====================================================================

#define LINK_MAGIC    0xA5
#define LINK_VERSION  2
#define LINK_PUSH_MS  500UL

struct __attribute__((packed)) LinkPacket {
  uint8_t  magic;      // LINK_MAGIC
  uint8_t  version;    // LINK_VERSION
  uint16_t seq;        // increments every push (detect a dead link)
  int16_t  weightL;    // grams
  int16_t  weightR;    // grams
  int16_t  tiltDeg10;  // degrees * 10
  int16_t  heightCm;   // -1 when the ultrasonic read timed out
  uint16_t accelG100;  // |a| in g * 100
  uint8_t  flags;      // see LINK_F_* below
  uint8_t  alarm;      // AlarmCode enum value (0 = OK)
  uint16_t uptimeS;    // millis()/1000, wraps after ~18 h
  int16_t  roll1Deg10; // accel #1 roll * 10
  int16_t  pitch1Deg10;// accel #1 pitch * 10
  int16_t  roll2Deg10; // accel #2 roll * 10
  int16_t  pitch2Deg10;// accel #2 pitch * 10
};

// flags bit map
#define LINK_F_FALL        0x01
#define LINK_F_TILT_UNBAL  0x02
#define LINK_F_WT_UNBAL    0x04
#define LINK_F_OVERLOAD    0x08
#define LINK_F_HEIGHT_OK   0x10
#define LINK_F_IMU_OK      0x20
#define LINK_F_IMU1_OK     0x40
#define LINK_F_IMU2_OK     0x80

// The wire format must never drift silently
static_assert(sizeof(LinkPacket) == 26, "LinkPacket size changed - bump LINK_VERSION");

#endif
