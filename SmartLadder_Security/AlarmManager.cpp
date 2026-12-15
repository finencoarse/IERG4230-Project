#include "AlarmManager.h"

AlarmManager::AlarmManager(Buzzer &bz)
  : buzzer(bz),
    display(OLED_WIDTH, OLED_HEIGHT, &Wire, -1),
    btnPrevPressed(false),
    btnPressStartMs(0),
    longPressHandled(false),
    lastOledMs(0) {
  memset(&state, 0, sizeof(state));
}

bool AlarmManager::begin() {
#if !ACK_BTN_IS_ANALOG
  #if BTN_USE_PULLUP
    pinMode(PIN_ACK_BTN, INPUT_PULLUP); // Nano: on-board switch SW11 to GND
  #else
    pinMode(PIN_ACK_BTN, INPUT);        // ESP: external 10k pulldown
  #endif
#endif
#if USE_OLED
  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR)) {
    Serial.println(F("[ERR] SSD1306 OLED allocation failed"));
    return false;
  }
#else
  return true;   // OLED disabled: no 1 KB framebuffer allocated
#endif
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(WHITE);
  display.setCursor(0, 0);
  display.println(F("SMART LADDER BOOT"));
  display.println(F(LADDER_ID));
  display.display();
  return true;
}

void AlarmManager::acknowledge() {
  if (state.active) {
    state.acknowledged = true;
    state.escalated = false;
    buzzer.setPattern(PATTERN_ACK_CHIRP);
  }
}

void AlarmManager::pollButton() {
  state.tareRequested = false;
#if ACK_BTN_IS_ANALOG
  bool pressed = (analogRead(PIN_ACK_BTN) > 512);
#elif BTN_ACTIVE_HIGH
  bool pressed = (digitalRead(PIN_ACK_BTN) == HIGH);
#else
  bool pressed = (digitalRead(PIN_ACK_BTN) == LOW);
#endif
  unsigned long now = millis();

  if (pressed && !btnPrevPressed) {
    btnPressStartMs = now;
    longPressHandled = false;
  } else if (pressed && btnPrevPressed) {
    if (!longPressHandled && (now - btnPressStartMs >= BTN_LONG_PRESS_MS)) {
      longPressHandled = true;
      state.tareRequested = true;
      buzzer.setPattern(PATTERN_ACK_CHIRP);
    }
  } else if (!pressed && btnPrevPressed) {
    if (!longPressHandled && (now - btnPressStartMs >= 35UL)) {
      acknowledge();
    }
  }
  btnPrevPressed = pressed;
}

void AlarmManager::update(const SensorTelemetry &t, bool gasHazard, bool peerAlert, const char *ipAddr) {
  pollButton();

  // Priority ranking (highest severity wins)
  AlarmCode nextCode = ALM_OK;
  if (t.fallDetected) {
    nextCode = ALM_FALL_DETECTED;
  } else if (gasHazard) {
    nextCode = ALM_GAS_HAZARD;
  } else if (t.weightOverload) {
    nextCode = ALM_OVERLOAD;
  } else if (t.heightTiltUnbalance) {
    nextCode = ALM_HEIGHT_TILT_UNBAL;
  } else if (t.weightUnbalance) {
    nextCode = ALM_WEIGHT_UNBAL;
  } else if (peerAlert) {
    nextCode = ALM_PEER_WARNING;
  }

  unsigned long now = millis();

  if (nextCode == ALM_OK) {
    if (state.active) {
      state.active = false;
      state.acknowledged = false;
      state.escalated = false;
      state.code = ALM_OK;
      buzzer.setPattern(PATTERN_NONE);
    }
  } else {
    // Re-arm alarm if a new fault or higher-priority fault occurs
    if (!state.active || nextCode > state.code) {
      state.active = true;
      state.acknowledged = false;
      state.escalated = false;
      state.triggeredAtMs = now;
    }
    state.code = nextCode;

    if (!state.acknowledged) {
      if (!state.escalated && (now - state.triggeredAtMs >= ACK_ESCALATE_MS)) {
        state.escalated = true;
      }

      if (nextCode == ALM_FALL_DETECTED || nextCode == ALM_GAS_HAZARD || nextCode == ALM_OVERLOAD) {
        buzzer.setPattern(PATTERN_CRITICAL);
      } else if (nextCode == ALM_PEER_WARNING) {
        buzzer.setPattern(PATTERN_PEER_ALERT);
      } else {
        buzzer.setPattern(PATTERN_WARNING);
      }
    } else {
      if (buzzer.getPattern() != PATTERN_ACK_CHIRP) {
        buzzer.setPattern(PATTERN_NONE);
      }
    }
  }

  buzzer.update();

  if (now - lastOledMs >= 250UL) {
    lastOledMs = now;
    renderOled(t, ipAddr);
  }
}

const char *AlarmManager::getCodeString() const {
  // Plain literals: on ESP8266 string constants already live in flash, and on
  // AVR they are far cheaper than the F() macro for a return value.
  switch (state.code) {
    case ALM_OK:                return "OK";
    case ALM_WEIGHT_UNBAL:      return "WT UNBALANCE";
    case ALM_HEIGHT_TILT_UNBAL: return "TILT UNBALANCE";
    case ALM_OVERLOAD:          return "OVERLOAD";
    case ALM_PEER_WARNING:      return "PEER ALERT";
    case ALM_GAS_HAZARD:        return "GAS HAZARD";
    case ALM_FALL_DETECTED:     return "FALL DETECTED";
    default:                    return "UNKNOWN";
  }
}

void AlarmManager::renderOled(const SensorTelemetry &t, const char *ipAddr) {
#if !USE_OLED
  (void)t; (void)ipAddr;
  return;
#endif
  display.clearDisplay();
  display.setCursor(0, 0);
  display.print(F(LADDER_ID));
  display.print(F(" "));
  if (ipAddr && ipAddr[0]) display.println(ipAddr);
  else display.println(F("NANO"));

  display.setCursor(0, 12);
  display.print(F("L:"));
  display.print(t.weightLeftG, 0);
  display.print(F("g R:"));
  display.print(t.weightRightG, 0);
  display.println(F("g"));

  display.setCursor(0, 24);
  display.print(F("Tilt:"));
  display.print(t.tiltDeg, 1);
  display.print(F("d H:"));
  if (t.heightValid) {
    display.print(t.heightCm, 0);
    display.println(F("cm"));
  } else {
    display.println(F("---"));
  }

  display.setCursor(0, 38);
  display.print(F("ALM: "));
  display.println(getCodeString());

  display.setCursor(0, 52);
  if (state.escalated) {
    display.println(F("! ESCALATED TO APP !"));
  } else if (state.active && !state.acknowledged) {
    unsigned long elapsed = millis() - state.triggeredAtMs;
    unsigned long rem = (elapsed < ACK_ESCALATE_MS)
                        ? (ACK_ESCALATE_MS - elapsed) / 1000UL : 0UL;
    display.print(F("PRESS ACK ("));
    display.print(rem);
    display.println(F("s)"));
  } else if (state.acknowledged) {
    display.println(F("MUTED / ACKED"));
  } else {
    display.println(F("STATUS: SAFE"));
  }
  display.display();
}