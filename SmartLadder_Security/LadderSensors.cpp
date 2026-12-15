#include "LadderSensors.h"
#include <math.h>

LadderSensors::LadderSensors()
{
  memset(&data, 0, sizeof(data));
  inFreeFall = false;
  freeFallStartMs = 0;
  lastImuMs = 0;
  motionUnbalanceUntilMs = 0;
  baselineTiltDeg = 0.0f;
  lastUsMs = 0;
  prevHeightCm = -1.0f;
}

bool LadderSensors::begin() {
#if USE_ULTRASONIC
  pinMode(PIN_US_TRIG, OUTPUT);
  digitalWrite(PIN_US_TRIG, LOW);
  pinMode(PIN_US_ECHO, INPUT);
#endif

#if USE_ANALOG_ACCEL
  accel1.begin(PIN_ACC1_X, PIN_ACC1_Y, PIN_ACC1_Z);
#if ACCEL_SHARE_Z
  // Sensor #2 Z is dead on NA7: sample sensor #1's live Z pin for both.
  accel2.begin(PIN_ACC2_X, PIN_ACC2_Y, PIN_ACC1_Z);
#else
  accel2.begin(PIN_ACC2_X, PIN_ACC2_Y, PIN_ACC2_Z);
#endif
  data.imu1Ok = accel1.isLive();
  data.imu2Ok = accel2.isLive();
  data.imuOk = data.imu1Ok || data.imu2Ok;
  baselineTiltDeg = 0.0f;
  if (!data.imu1Ok) Serial.println(F("[WARN] accel #1 has a channel at 0 V / 5 V - check NA0/NA1/NA2"));
  if (!data.imu2Ok) Serial.println(F("[WARN] accel #2 has a channel at 0 V / 5 V - check NA3/NA6/NA7"));
#else
  data.imuOk = imu.enableDefault();
  data.imu1Ok = data.imuOk;
  data.imu2Ok = false;
  if (!data.imuOk) {
    Serial.println(F("[WARN] LIS3DSH init failed - check I2C wiring (0x1D)"));
  } else {
    float gx, gy, gz;
    if (imu.readAccelG(&gx, &gy, &gz)) {
      baselineTiltDeg = atan2f(gy, sqrtf(gx * gx + gz * gz)) * 57.29578f;
    }
  }
#endif

  weights.begin();
  tareWeights();
  return data.imuOk;
}

void LadderSensors::tareWeights() {
  weights.tare();
  data.weightLeftG = 0.0f;
  data.weightRightG = 0.0f;
  data.weightTotalG = 0.0f;
  data.weightImbalancePct = 0.0f;
  data.weightUnbalance = false;
  data.weightOverload = false;
}

void LadderSensors::clearFallLatch() {
  data.fallDetected = false;
  inFreeFall = false;
}

// ---------------------------------------------------------------------
//  Gateway mode: the Nano already filtered, compared and latched, so just
//  mirror its decisions instead of recomputing them from absent hardware.
//  The fall flag is OR-ed in because the Nano latches it until an ACK.
// ---------------------------------------------------------------------
bool LadderSensors::applyLinkPacket(const LinkPacket &p) {
  if (p.magic != LINK_MAGIC || p.version != LINK_VERSION) return false;

  data.weightLeftG  = (p.weightL < 0) ? 0.0f : (float)p.weightL;
  data.weightRightG = (p.weightR < 0) ? 0.0f : (float)p.weightR;
  data.weightTotalG = data.weightLeftG + data.weightRightG;

  float diff = fabsf(data.weightLeftG - data.weightRightG);
  data.weightImbalancePct = (data.weightTotalG >= WEIGHT_MIN_ACTIVE_G)
                            ? (diff / data.weightTotalG) * 100.0f : 0.0f;
  data.weightUnbalance = (p.flags & LINK_F_WT_UNBAL) != 0;
  data.weightOverload  = (p.flags & LINK_F_OVERLOAD) != 0;

  data.tiltDeg             = (float)p.tiltDeg10 / 10.0f;
  data.heightTiltUnbalance = (p.flags & LINK_F_TILT_UNBAL) != 0;

  data.heightValid = (p.flags & LINK_F_HEIGHT_OK) != 0;
  data.heightCm    = (p.heightCm < 0) ? 0.0f : (float)p.heightCm;

  data.accelMagG = (float)p.accelG100 / 100.0f;
  data.roll1Deg  = (float)p.roll1Deg10 / 10.0f;
  data.pitch1Deg = (float)p.pitch1Deg10 / 10.0f;
  data.roll2Deg  = (float)p.roll2Deg10 / 10.0f;
  data.pitch2Deg = (float)p.pitch2Deg10 / 10.0f;
  data.imu1Ok    = (p.flags & LINK_F_IMU1_OK) != 0;
  data.imu2Ok    = (p.flags & LINK_F_IMU2_OK) != 0;
  data.imuOk     = ((p.flags & LINK_F_IMU_OK) != 0) || data.imu1Ok || data.imu2Ok;

  if (p.flags & LINK_F_FALL) data.fallDetected = true;   // latched

  lastLinkMs  = millis();
  lastLinkSeq = p.seq;
  return true;
}

void LadderSensors::update() {
  updateWeight();
  updateImuAndFall();
#if USE_ULTRASONIC
  updateUltrasonic();
#endif
}

void LadderSensors::updateWeight() {
  weights.update();
  data.weightLeftG = weights.leftG();
  data.weightRightG = weights.rightG();
  data.weightTotalG = weights.totalG();
  data.weightImbalancePct = weights.imbalancePct();
  data.weightUnbalance = weights.unbalanced();
  data.weightOverload = weights.overloaded();
}

void LadderSensors::updateImuAndFall() {
  unsigned long now = millis();
  if (now - lastImuMs < 20UL) return; // Poll at 50 Hz
  lastImuMs = now;

#if USE_ANALOG_ACCEL
  accel1.update();
  accel2.update();
  data.roll1Deg = accel1.rollDeg();
  data.pitch1Deg = accel1.pitchDeg();
  data.roll2Deg = accel2.rollDeg();
  data.pitch2Deg = accel2.pitchDeg();
  data.imu1Ok = accel1.isLive();
  data.imu2Ok = accel2.isLive();
  data.imuOk = data.imu1Ok || data.imu2Ok;
  data.accelMagG = data.imu1Ok ? accel1.magnitudeG()
                               : (data.imu2Ok ? accel2.magnitudeG() : 0.0f);
  data.tiltDeg = data.imu1Ok ? accel1.rollDeg()
                             : (data.imu2Ok ? accel2.rollDeg() : 0.0f);
  float motionG = 0.0f;
  if (data.imu1Ok) motionG = fmaxf(motionG, accel1.motionG());
  if (data.imu2Ok) motionG = fmaxf(motionG, accel2.motionG());
  if (motionG >= MOTION_UNBALANCE_G) {
    motionUnbalanceUntilMs = now + MOTION_UNBALANCE_HOLD_MS;
  }
  if (!data.imuOk) {
    data.heightTiltUnbalance = false;
    motionUnbalanceUntilMs = 0;
    return;
  }
#else
  float gx = 0, gy = 0, gz = 0;
  if (!imu.readAccelG(&gx, &gy, &gz)) {
    data.imuOk = false;
    data.imu1Ok = false;
    data.imu2Ok = false;
    return;
  }
  data.imuOk = true;
  data.imu1Ok = true;
  data.imu2Ok = false;
  data.accelMagG = sqrtf(gx * gx + gy * gy + gz * gz);
  data.tiltDeg = atan2f(gy, sqrtf(gx * gx + gz * gz)) * 57.29578f;
  data.roll1Deg = data.tiltDeg;
  data.pitch1Deg = 0.0f;
  data.roll2Deg = 0.0f;
  data.pitch2Deg = 0.0f;
#endif

  // Tilt unbalance: steady lean from the primary sensor, or a sudden 3-axis
  // motion change from either accelerometer. The hold keeps the flag visible
  // across the 500 ms Nano-to-ESP telemetry frames.
  if (data.accelMagG > 0.7f && data.accelMagG < 1.3f) {
    data.heightTiltUnbalance = (fabsf(data.tiltDeg) > TILT_UNBALANCE_DEG) ||
                               (now < motionUnbalanceUntilMs);
  } else if (now < motionUnbalanceUntilMs) {
    data.heightTiltUnbalance = true;
  }

  // Fall Detection State Machine:
  // 1) Detect sustained free-fall (< 0.45g for >= 40 ms)
  if (!inFreeFall) {
    if (data.accelMagG < FALL_FREEFALL_G) {
      if (freeFallStartMs == 0) {
        freeFallStartMs = now;
      } else if (now - freeFallStartMs >= FALL_FREEFALL_MIN_MS) {
        inFreeFall = true;
      }
    } else {
      freeFallStartMs = 0;
    }
  } else {
    // 2) Confirm with impact spike OR severe orientation change within window
    bool impact = (data.accelMagG > FALL_IMPACT_G);
    bool severeTilt = (fabsf(data.tiltDeg - baselineTiltDeg) > FALL_SEVERE_TILT_DEG);

    if (impact || severeTilt) {
      data.fallDetected = true;
      inFreeFall = false;
      freeFallStartMs = 0;
    } else if (now - freeFallStartMs > FALL_WINDOW_MS) {
      // Timeout without impact/tilt -> reset
      inFreeFall = false;
      freeFallStartMs = 0;
    }
  }
}

void LadderSensors::updateUltrasonic() {
#if USE_ULTRASONIC
  unsigned long now = millis();
  if (now - lastUsMs < US_POLL_INTERVAL_MS) return;
  lastUsMs = now;

  digitalWrite(PIN_US_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_US_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_US_TRIG, LOW);

  unsigned long duration = pulseIn(PIN_US_ECHO, HIGH, US_TIMEOUT_US);
  if (duration == 0) {
    data.heightValid = false;
    return;
  }

  float distCm = ((float)duration / 2.0f) / 29.1f;
  data.heightValid = true;

  // Secondary fall trigger: abrupt vertical drop combined with high accel delta
  if (prevHeightCm > 0.0f && (prevHeightCm - distCm) > HEIGHT_DROP_FALL_CM) {
    if (fabsf(data.accelMagG - 1.0f) > 0.6f || fabsf(data.tiltDeg) > 35.0f) {
      data.fallDetected = true;
    }
  }

  prevHeightCm = distCm;
  data.heightCm = distCm;
#else
  data.heightValid = false;
  data.heightCm = 0.0f;
#endif
}
