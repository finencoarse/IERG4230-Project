// LIS3DSH stub, same guard trick as Weight.h.
#ifndef MEMS3AXIS_h
#define MEMS3AXIS_h
#include "Arduino.h"
class LIS3DSH {
 public:
  bool enableDefault() { return true; }
  bool readAccelG(float *x, float *y, float *z) { *x = 0; *y = 0; *z = 1.0f; return true; }
};
#endif
