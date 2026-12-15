#ifndef ALARM_MANAGER_H
#define ALARM_MANAGER_H

#include <Arduino.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "Config.h"
#include "Buzzer.h"
#include "LadderSensors.h"

enum AlarmCode {
  ALM_OK = 0,
  ALM_WEIGHT_UNBAL,
  ALM_HEIGHT_TILT_UNBAL,
  ALM_OVERLOAD,
  ALM_PEER_WARNING,
  ALM_GAS_HAZARD,
  ALM_FALL_DETECTED
};

struct AlarmState {
  AlarmCode code;
  bool active;
  bool acknowledged;
  bool escalated;         // True if unacknowledged >= ACK_ESCALATE_MS
  unsigned long triggeredAtMs;
  bool tareRequested;
};

class AlarmManager {
  public:
    AlarmManager(Buzzer &buzzer);
    bool begin();
    // ipAddr is a plain C string: the ESP passes webApp.getIpString().c_str()
    // and the Nano passes "", which keeps AVR clear of String allocations.
    void update(const SensorTelemetry &t, bool gasHazard, bool peerAlert, const char *ipAddr);
    void acknowledge();
    const AlarmState& getState() const { return state; }
    const char *getCodeString() const;   // returns a string literal, no heap

  private:
    void pollButton();
    void renderOled(const SensorTelemetry &t, const char *ipAddr);

    Buzzer &buzzer;
    Adafruit_SSD1306 display;
    AlarmState state;

    bool btnPrevPressed;
    unsigned long btnPressStartMs;
    bool longPressHandled;
    unsigned long lastOledMs;
};

#endif