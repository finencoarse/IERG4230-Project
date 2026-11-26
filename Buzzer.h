#ifndef __BUZZER_h
#define __BUZZER_h

#include "Arduino.h"
#include "pitches.h"

enum AlarmPattern {
  PATTERN_NONE = 0,
  PATTERN_WARNING,     // Slow intermittent beep (imbalance / overload)
  PATTERN_CRITICAL,    // Rapid high-low siren (fall / gas emergency)
  PATTERN_PEER_ALERT,  // Double-chirp (nearby ladder alert)
  PATTERN_ACK_CHIRP    // Brief confirmation chirp
};

class Buzzer {
  public:
    Buzzer(int pinBuzzer);
    Buzzer(int pinBuzzer, int pinLED);

    // Non-blocking pattern engine (call update() every loop)
    void setPattern(AlarmPattern pattern);
    AlarmPattern getPattern() const { return this->activePattern; }
    void silence();
    void update();

    // Legacy / short blocking helpers (yield-safe)
    void begin(int pause);
    void end(int pause);
    void sound(int note, int duration);

  private:
    int pinBuzzer;
    int pinLED;
    int pause;
    AlarmPattern activePattern;
    unsigned long lastStepMs;
    uint8_t stepIndex;
    bool toneOn;
};

#endif