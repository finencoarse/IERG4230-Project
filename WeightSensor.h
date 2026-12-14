#ifndef WEIGHT_SENSOR_H
#define WEIGHT_SENSOR_H

#include <Arduino.h>
#include "Config.h"
#include "Weight.h"

// High-level weight-sensor module for SmartLadder.
// Wraps the HX711 driver (Weight.h), does the boot tare, polls the
// conversions without blocking the main loop, and exposes left/right/total
// weight plus the imbalance/overload flags used by SensorTelemetry.
class WeightSensor {
  public:
    WeightSensor();
    void begin();
    void update();
    void tare();
    float leftG() const { return leftG_; }
    float rightG() const { return rightG_; }
    float totalG() const { return totalG_; }
    float imbalancePct() const { return imbalancePct_; }
    bool unbalanced() const { return unbalanced_; }
    bool overloaded() const { return overloaded_; }
  private:
    void updateDerived();
    float leftG_;
    float rightG_;
    float totalG_;
    float imbalancePct_;
    bool  unbalanced_;
    bool  overloaded_;
#if USE_DUAL_HX711
    HX711 scaleLeft;
    HX711 scaleRight;
#else
    HX711 scaleShared;
    enum MuxState {
      MUX_READ_LEFT = 0,
      MUX_SETTLE_RIGHT,
      MUX_READ_RIGHT,
      MUX_SETTLE_LEFT
    } muxState;
    uint8_t settleDiscardCount;
    long offsetLeft;
    long offsetRight;
#endif
};

#endif // WEIGHT_SENSOR_H
