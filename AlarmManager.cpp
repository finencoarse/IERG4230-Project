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
  pinMode(PIN_ACK_BTN, INPUT); // External 10k pulldown on GPIO15
#endif
  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_I2C_ADDR)) {
    Serial.println(F("[ERR] SSD1306 OLED allocation failed"));
    return false;
  }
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
#else
  bool pressed = (digitalRead(PIN_ACK_BTN) == HIGH);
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

void AlarmManager::update(const SensorTelemetry &t, bool gasHazard, bool peerAlert, const String &ipAddr) {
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

String AlarmManager::getCodeString() const {
  switch (state.code) {
    case ALM_OK:                return F("OK");
    case ALM_WEIGHT_UNBAL:      return F("WT UNBALANCE");
    case ALM_HEIGHT_TILT_UNBAL: return F("TILT UNBALANCE");
    case ALM_OVERLOAD:          return F("OVERLOAD");
    case ALM_PEER_WARNING:      return F("PEER ALERT");
    case ALM_GAS_HAZARD:        return F("GAS HAZARD");
    case ALM_FALL_DETECTED:     return F("FALL DETECTED");
    default:                    return F("UNKNOWN");
  }
}

void AlarmManager::renderOled(const SensorTelemetry &t, const String &ipAddr) {
  display.clearDisplay();
  display.setCursor(0, 0);
  display.print(F(LADDER_ID));
  display.print(F(" "));
  display.println(ipAddr);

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
    unsigned long rem = (ACK_ESCALATE_MS - (millis() - state.triggeredAtMs)) / 1000UL;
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