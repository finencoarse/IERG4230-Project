#ifndef LADDER_SENSORS_H
#define LADDER_SENSORS_H

#include <Arduino.h>
#include "Config.h"
#include "WeightSensor.h"
#if USE_ANALOG_ACCEL
  #include "AnalogAccel.h"
#else
  #include "MEMS3AXIS.h"
#endif
#include "LinkPacket.h"   // telemetry frame pushed by the Nano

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
  bool  heightTiltUnbalance;  // L/R height uneven: steady tilt or sudden motion change
  float heightCm;             // Climber / ground distance from HC-SR04
  bool  heightValid;

  // Fall Detection (Sensor Fusion)
  float accelMagG;            // Total |a| in g
  bool  fallDetected;         // Latched until cleared

  // Per-sensor angles, measured relative to the pose at power-on
  float roll1Deg;
  float pitch1Deg;
  float roll2Deg;
  float pitch2Deg;

  // Sensor Health
  bool  imuOk;
  bool  imu1Ok;
  bool  imu2Ok;
};

class LadderSensors {
  public:
    LadderSensors();
    bool begin();
    void update();
    void tareWeights();
    void clearFallLatch();
    const SensorTelemetry& getTelemetry() const { return data; }

    // Gateway mode: replace the local readings with a frame received from the
    // Nano. Returns false (and changes nothing) if the frame is not ours.
    bool applyLinkPacket(const LinkPacket &p);
    uint16_t linkSeq() const { return lastLinkSeq; }
    unsigned long linkAgeMs() const { return lastLinkMs ? (millis() - lastLinkMs) : 0; }
    bool linkAlive() const {
      return lastLinkMs != 0 && (millis() - lastLinkMs) < NANO_LINK_TIMEOUT_MS;
    }

  private:
    void updateWeight();
    void updateImuAndFall();
    void updateUltrasonic();

    SensorTelemetry data;
#if USE_ANALOG_ACCEL
    AnalogAccel accel1;
    AnalogAccel accel2;
#else
    LIS3DSH imu;
#endif
    WeightSensor weights;

    // Fall state machine
    bool inFreeFall;
    unsigned long freeFallStartMs;
    unsigned long lastImuMs;
    unsigned long motionUnbalanceUntilMs;
    float baselineTiltDeg;

    // Ultrasonic timing
    unsigned long lastUsMs;
    float prevHeightCm;

    // Nano link bookkeeping (gateway build only, harmless elsewhere)
    unsigned long lastLinkMs = 0;
    uint16_t      lastLinkSeq = 0;
};

#endif
