#ifndef ANALOG_ACCEL_H
#define ANALOG_ACCEL_H

#include <Arduino.h>

/** One 3-axis analog accelerometer (three ADC pins).
 *  Roll and pitch are measured relative to the pose captured by begin(),
 *  so a module with unknown zero-g offsets reads 0 deg at power-on.
 *  Each instance is independent: if one sensor dies, the other still works.
 */
class AnalogAccel {
  public:
    AnalogAccel();

    void begin(uint8_t pinX, uint8_t pinY, uint8_t pinZ);
    void update();

    bool axesOk() const { return axesOk_; }
    bool isLive() const { return live_; }
    float rollDeg() const { return rollRel_; }
    float pitchDeg() const { return pitchRel_; }
    float magnitudeG() const { return magRel_; }
    float motionG() const { return motionG_; }

  private:
    static float norm3(const float *v);
    static float wrap180(float a);

    uint8_t pinX_, pinY_, pinZ_;
    float rest_[3], cur_[3], prevRaw_[3];
    float restMag_, restRoll_, restPitch_;
    float rollRel_, pitchRel_, magRel_;
    float motionG_;
    bool axesOk_, live_, motionInit_;
};

#endif // ANALOG_ACCEL_H
