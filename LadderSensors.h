#ifndef LADDER_SENSORS_H
#define LADDER_SENSORS_H

#include <Arduino.h>
#include "Config.h"
#include "Weight.h"
#include "MEMS3AXIS.h"

struct SensorTelemetry {
  // Weight
  float weightLeftG;
  float weightRightG;
  float weightTotalG;
  float weightImbalancePct;
  bool  weightUnbalance;
  bool  weightOverload;

  // Height & Tilt
  float tiltDeg;              // Left-Right rail angle from horizontal
  bool  heightTiltUnbalance;  // L/R height uneven via LIS3DSH tilt
  float heightCm;             // Climber / ground distance from HC-SR04
  bool  heightValid;

  // Fall Detection (Sensor Fusion)
  float accelMagG;            // Total |a| in g
  bool  fallDetected;         // Latched until cleared

  // Sensor Health
  bool  imuOk;
};

class LadderSensors {
  public:
    LadderSensors();
    bool begin();
    void update();
    void tareWeights();
    void clearFallLatch();
    const SensorTelemetry& getTelemetry() const { return data; }

  private:
    void updateWeight();
    void updateImuAndFall();
    void updateUltrasonic();

    SensorTelemetry data;
    LIS3DSH imu;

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

    // Fall state machine
    bool inFreeFall;
    unsigned long freeFallStartMs;
    unsigned long lastImuMs;
    float baselineTiltDeg;

    // Ultrasonic timing
    unsigned long lastUsMs;
    float prevHeightCm;
};

#endif