#pragma once
#include <stdint.h>
class TwoWire {
 public:
  void begin(int, int) {}
  void begin(int, int, uint8_t) {}
  void begin() {}
  void setClock(uint32_t) {}
  void setClockStretchLimit(uint32_t) {}
};
extern TwoWire Wire;
