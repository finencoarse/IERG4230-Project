#include "WeightSensor.h"
#include <math.h>

WeightSensor::WeightSensor()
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
  leftG_ = 0.0f;
  rightG_ = 0.0f;
  totalG_ = 0.0f;
  imbalancePct_ = 0.0f;
  unbalanced_ = false;
  overloaded_ = false;
}

void WeightSensor::begin() {
#if USE_DUAL_HX711
  scaleLeft.set_scale(HX711_SCALE_LEFT);
  scaleRight.set_scale(HX711_SCALE_RIGHT);
#else
  scaleShared.set_gain_nonblocking(128);
#endif
}

void WeightSensor::tare() {
#if USE_DUAL_HX711
  scaleLeft.set_scale(HX711_SCALE_LEFT);
  scaleRight.set_scale(HX711_SCALE_RIGHT);
  scaleLeft.tare(10);
  scaleRight.tare(10);
#else
  scaleShared.set_gain(128);
  delay(420);
  offsetLeft = scaleShared.read_average(8);
  scaleShared.set_gain(32);
  delay(420);
  offsetRight = scaleShared.read_average(8);
  scaleShared.set_gain_nonblocking(128);
  muxState = MUX_SETTLE_LEFT;
  settleDiscardCount = 4;
#endif
  leftG_ = 0.0f;
  rightG_ = 0.0f;
  totalG_ = 0.0f;
  imbalancePct_ = 0.0f;
  unbalanced_ = false;
  overloaded_ = false;
}

void WeightSensor::update() {
#if USE_DUAL_HX711
  long raw;
  if (scaleLeft.read_nonblocking(raw)) {
    float g = (float)(raw - scaleLeft.get_offset()) / HX711_SCALE_LEFT;
    leftG_ = (g < 0.0f) ? 0.0f : g;
  }
  if (scaleRight.read_nonblocking(raw)) {
    float g = (float)(raw - scaleRight.get_offset()) / HX711_SCALE_RIGHT;
    rightG_ = (g < 0.0f) ? 0.0f : g;
  }
#else
  if (scaleShared.is_ready()) {
    long raw = 0;
    switch (muxState) {
      case MUX_SETTLE_LEFT:
        scaleShared.set_gain_nonblocking(128);
        scaleShared.read();
        if (--settleDiscardCount == 0) muxState = MUX_READ_LEFT;
        break;
      case MUX_READ_LEFT:
        scaleShared.set_gain_nonblocking(32);
        raw = scaleShared.read();
        {
          float g = (float)(raw - offsetLeft) / HX711_SCALE_LEFT;
          leftG_ = (g < 0.0f) ? 0.0f : g;
        }
        settleDiscardCount = 4;
        muxState = MUX_SETTLE_RIGHT;
        break;
      case MUX_SETTLE_RIGHT:
        scaleShared.set_gain_nonblocking(32);
        scaleShared.read();
        if (--settleDiscardCount == 0) muxState = MUX_READ_RIGHT;
        break;
      case MUX_READ_RIGHT:
        scaleShared.set_gain_nonblocking(128);
        raw = scaleShared.read();
        {
          float g = (float)(raw - offsetRight) / HX711_SCALE_RIGHT;
          rightG_ = (g < 0.0f) ? 0.0f : g;
        }
        settleDiscardCount = 4;
        muxState = MUX_SETTLE_LEFT;
        break;
    }
  }
#endif
  updateDerived();
}

void WeightSensor::updateDerived() {
  totalG_ = leftG_ + rightG_;
  overloaded_ = (totalG_ > WEIGHT_MAX_TOTAL_G);
  float diff = fabsf(leftG_ - rightG_);
  if (totalG_ >= WEIGHT_MIN_ACTIVE_G) {
    imbalancePct_ = (diff / totalG_) * 100.0f;
    unbalanced_ = (diff > WEIGHT_UNBAL_MIN_DIFF_G) &&
                  ((diff / totalG_) > WEIGHT_UNBAL_RATIO);
  } else {
    imbalancePct_ = 0.0f;
    unbalanced_ = false;
  }
}
