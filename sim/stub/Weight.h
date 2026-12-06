// HX711 stub. Uses the SAME include guard as the real Weight.h so the host
// build can force-include this one and skip the AVR-oriented original.
#ifndef Weight_h
#define Weight_h
#include "Arduino.h"
class HX711 {
 public:
  HX711(byte, byte, byte = 128) {}
  bool is_ready() { return true; }
  void set_gain(byte) {}
  void set_gain_nonblocking(byte) {}
  long read() { return 0; }
  bool read_nonblocking(long &v) { v = 0; return true; }
  long read_average(byte = 10) { return 0; }
  void tare(byte = 10) {}
  void set_scale(float) {}
  long get_offset() { return 0; }
};
#endif
