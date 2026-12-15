#include "AnalogAccel.h"
#include <math.h>

#define FILTER_ALPHA 0.25f
#define ACCEL_RAD_TO_DEG 57.29578f

AnalogAccel::AnalogAccel()
  : pinX_(0), pinY_(1), pinZ_(2),   // real pins are passed to begin(); numeric defaults keep the ESP build compiling
    restMag_(1.0f), restRoll_(0.0f), restPitch_(0.0f),
    rollRel_(0.0f), pitchRel_(0.0f), magRel_(1.0f),
    motionG_(0.0f), axesOk_(false), live_(false), motionInit_(false) {
  for (uint8_t i = 0; i < 3; i++) { rest_[i] = 0.0f; cur_[i] = 0.0f; prevRaw_[i] = 0.0f; }
}

float AnalogAccel::norm3(const float *v) {
  return sqrtf(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
}

float AnalogAccel::wrap180(float a) {
  while (a > 180.0f) a -= 360.0f;
  while (a < -180.0f) a += 360.0f;
  return a;
}

void AnalogAccel::begin(uint8_t pinX, uint8_t pinY, uint8_t pinZ) {
  pinX_ = pinX; pinY_ = pinY; pinZ_ = pinZ;
  const uint8_t pins[3] = {pinX_, pinY_, pinZ_};
  for (uint8_t i = 0; i < 3; i++) { rest_[i] = 0.0f; cur_[i] = 0.0f; }
  for (uint16_t n = 0; n < 60; n++) {
    for (uint8_t i = 0; i < 3; i++) rest_[i] += (float)analogRead(pins[i]);
    delay(10);
  }
  for (uint8_t i = 0; i < 3; i++) {
    rest_[i] /= 60.0f;
    cur_[i] = rest_[i];
    prevRaw_[i] = rest_[i];
  }
  restMag_ = norm3(rest_);
  if (restMag_ < 1.0f) restMag_ = 1.0f;
  restRoll_ = atan2f(rest_[1], rest_[2]) * ACCEL_RAD_TO_DEG;
  restPitch_ = atan2f(rest_[0], sqrtf(rest_[1] * rest_[1] + rest_[2] * rest_[2])) * ACCEL_RAD_TO_DEG;

  axesOk_ = true;
  for (uint8_t i = 0; i < 3; i++) {
    if (rest_[i] < 25.0f || rest_[i] > 1000.0f) axesOk_ = false;
  }
  live_ = axesOk_;
  rollRel_ = 0.0f;
  pitchRel_ = 0.0f;
  magRel_ = 1.0f;
  motionG_ = 0.0f;
  motionInit_ = false;
}

void AnalogAccel::update() {
  const uint8_t pins[3] = {pinX_, pinY_, pinZ_};
  float raw[3];
  for (uint8_t i = 0; i < 3; i++) {
    raw[i] = (float)analogRead(pins[i]);
    cur_[i] += FILTER_ALPHA * (raw[i] - cur_[i]);
  }
  // Magnitude of the raw 3-D vector change since the previous 50 Hz sample.
  // This is independent of the absolute roll/pitch convention, so a bad
  // shared Z channel does not hide a real jolt. Scaled to g using restMag_.
  if (motionInit_) {
    float dx = (raw[0] - prevRaw_[0]) / restMag_;
    float dy = (raw[1] - prevRaw_[1]) / restMag_;
    float dz = (raw[2] - prevRaw_[2]) / restMag_;
    motionG_ = sqrtf(dx * dx + dy * dy + dz * dz);
  } else {
    motionG_ = 0.0f;
    motionInit_ = true;
  }
  for (uint8_t i = 0; i < 3; i++) prevRaw_[i] = raw[i];
  magRel_ = norm3(cur_) / restMag_;
  live_ = axesOk_ && (magRel_ > 0.5f && magRel_ < 2.5f);
  float roll = atan2f(cur_[1], cur_[2]) * ACCEL_RAD_TO_DEG;
  float pitch = atan2f(cur_[0], sqrtf(cur_[1] * cur_[1] + cur_[2] * cur_[2])) * ACCEL_RAD_TO_DEG;
  rollRel_ = wrap180(roll - restRoll_);
  pitchRel_ = wrap180(pitch - restPitch_);
}
