#include "LadderSensors.h"
#include <math.h>

LadderSensors::LadderSensors()
#if USE_DUAL_HX711
  : scaleLeft(PIN_HX711_DT_L, PIN_HX711_SCK, 128),
    scaleRight(PIN_HX711_DT_R, PIN_HX711_SCK, 128)
#else
  : scaleShared(PIN_HX711_DT_L, PIN_HX711_SCK, 128),
    muxState(MUX_READ_LEFT),
    settleDiscardCount(0),
    offsetLeft(0),
    offsetRight(0)
#endif
{
  memset(&data, 0, sizeof(data));
  inFreeFall = false;
  freeFallStartMs = 0;
  lastImuMs = 0;
  baselineTiltDeg = 0.0f;
  lastUsMs = 0;
  prevHeightCm = -1.0f;
}

bool LadderSensors::begin() {
  pinMode(PIN_US_TRIG, OUTPUT);
  digitalWrite(PIN_US_TRIG, LOW);
  pinMode(PIN_US_ECHO, INPUT);

  data.imuOk = imu.enableDefault();
  if (!data.imuOk) {
    Serial.println(F("[WARN] LIS3DSH init failed - check I2C wiring (0x1D)"));
  } else {
    float gx, gy, gz;
    if (imu.readAccelG(&gx, &gy, &gz)) {
      baselineTiltDeg = atan2f(gy, sqrtf(gx * gx + gz * gz)) * 57.29578f;
    }
  }

  tareWeights();
  return data.imuOk;
}

void LadderSensors::tareWeights() {
#if USE_DUAL_HX711
  scaleLeft.set_scale(HX711_SCALE_LEFT);
  scaleRight.set_scale(HX711_SCALE_RIGHT);
  scaleLeft.tare(10);
  scaleRight.tare(10);
#else
  scaleShared.set_gain(128);
  delay(420); // Wait for Ch A settling
  offsetLeft = scaleShared.read_average(8);

  scaleShared.set_gain(32);
  delay(420); // Wait for Ch B settling
  offsetRight = scaleShared.read_average(8);

  scaleShared.set_gain_nonblocking(128);
  muxState = MUX_SETTLE_LEFT;
  settleDiscardCount = 4;
#endif
  data.weightLeftG = 0.0f;
  data.weightRightG = 0.0f;
  data.weightTotalG = 0.0f;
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
  data.imuOk     = (p.flags & LINK_F_IMU_OK) != 0;

  if (p.flags & LINK_F_FALL) data.fallDetected = true;   // latched

  lastLinkMs  = millis();
  lastLinkSeq = p.seq;
  return true;
}

void LadderSensors::update() {
  updateWeight();
  updateImuAndFall();
  updateUltrasonic();
}

void LadderSensors::updateWeight() {
#if USE_DUAL_HX711
  long raw;
  if (scaleLeft.read_nonblocking(raw)) {
    float g = (float)(raw - scaleLeft.get_offset()) / HX711_SCALE_LEFT;
    data.weightLeftG = (g < 0.0f) ? 0.0f : g;
  }
  if (scaleRight.read_nonblocking(raw)) {
    float g = (float)(raw - scaleRight.get_offset()) / HX711_SCALE_RIGHT;
    data.weightRightG = (g < 0.0f) ? 0.0f : g;
  }
#else
  // Single HX711 mux state machine: discards 4 conversions (~400 ms @ 10 SPS)
  // after switching between Ch A (128) and Ch B (32) per HX711 datasheet Table 2.
  long raw = 0;
  if (!scaleShared.is_ready()) return;

  switch (muxState) {
    case MUX_SETTLE_LEFT:
      scaleShared.set_gain_nonblocking(128);
      scaleShared.read();
      if (--settleDiscardCount == 0) {
        muxState = MUX_READ_LEFT;
      }
      break;

    case MUX_READ_LEFT:
      // Schedule next conversion on Ch B (32) during trailing clock pulses
      scaleShared.set_gain_nonblocking(32);
      raw = scaleShared.read();
      {
        float g = (float)(raw - offsetLeft) / HX711_SCALE_LEFT;
        data.weightLeftG = (g < 0.0f) ? 0.0f : g;
      }
      settleDiscardCount = 4;
      muxState = MUX_SETTLE_RIGHT;
      break;

    case MUX_SETTLE_RIGHT:
      scaleShared.set_gain_nonblocking(32);
      scaleShared.read();
      if (--settleDiscardCount == 0) {
        muxState = MUX_READ_RIGHT;
      }
      break;

    case MUX_READ_RIGHT:
      // Schedule next conversion on Ch A (128)
      scaleShared.set_gain_nonblocking(128);
      raw = scaleShared.read();
      {
        float g = (float)(raw - offsetRight) / HX711_SCALE_RIGHT;
        data.weightRightG = (g < 0.0f) ? 0.0f : g;
      }
      settleDiscardCount = 4;
      muxState = MUX_SETTLE_LEFT;
      break;
  }
#endif

  data.weightTotalG = data.weightLeftG + data.weightRightG;
  data.weightOverload = (data.weightTotalG > WEIGHT_MAX_TOTAL_G);

  float diff = fabsf(data.weightLeftG - data.weightRightG);
  if (data.weightTotalG >= WEIGHT_MIN_ACTIVE_G) {
    data.weightImbalancePct = (diff / data.weightTotalG) * 100.0f;
    data.weightUnbalance = (diff > WEIGHT_UNBAL_MIN_DIFF_G) &&
                           ((diff / data.weightTotalG) > WEIGHT_UNBAL_RATIO);
  } else {
    data.weightImbalancePct = 0.0f;
    data.weightUnbalance = false;
  }
}

void LadderSensors::updateImuAndFall() {
  unsigned long now = millis();
  if (now - lastImuMs < 20UL) return; // Poll at 50 Hz
  lastImuMs = now;

  float gx = 0, gy = 0, gz = 0;
  if (!imu.readAccelG(&gx, &gy, &gz)) {
    data.imuOk = false;
    return;
  }
  data.imuOk = true;

  data.accelMagG = sqrtf(gx * gx + gy * gy + gz * gz);

  // Roll angle across Left-Right ladder rails (Y-axis vs X/Z plane)
  data.tiltDeg = atan2f(gy, sqrtf(gx * gx + gz * gz)) * 57.29578f;

  // Low-pass filter tilt check when not in freefall
  if (data.accelMagG > 0.7f && data.accelMagG < 1.3f) {
    data.heightTiltUnbalance = (fabsf(data.tiltDeg) > TILT_UNBALANCE_DEG);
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
}