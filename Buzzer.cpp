#include "Buzzer.h"

Buzzer::Buzzer(int pinBuzzer) {
  this->pinBuzzer = pinBuzzer;
  this->pinLED = -1;
  this->pause = 0;
  this->activePattern = PATTERN_NONE;
  this->lastStepMs = 0;
  this->stepIndex = 0;
  this->toneOn = false;
  pinMode(pinBuzzer, OUTPUT);
  digitalWrite(pinBuzzer, LOW);
}

Buzzer::Buzzer(int pinBuzzer, int pinLED) {
  this->pinBuzzer = pinBuzzer;
  // On the Nano both macros are ND3 (LED1 is hard-wired across the buzzer
  // pin). Driving the same pin as a status LED would force it HIGH and
  // hold the buzzer on, so refuse to mirror it.
  this->pinLED = (pinLED == pinBuzzer) ? -1 : pinLED;
  this->pause = 0;
  this->activePattern = PATTERN_NONE;
  this->lastStepMs = 0;
  this->stepIndex = 0;
  this->toneOn = false;
  pinMode(pinBuzzer, OUTPUT);
  digitalWrite(pinBuzzer, LOW);
  if (this->pinLED != -1) {
    pinMode(this->pinLED, OUTPUT);
    digitalWrite(this->pinLED, HIGH); // Active-LOW off by default on ESP8266 GPIO16
  }
}

void Buzzer::setPattern(AlarmPattern pattern) {
  if (this->activePattern == pattern) return;
  this->activePattern = pattern;
  this->stepIndex = 0;
  this->lastStepMs = 0; // Trigger immediately on next update()
  if (pattern == PATTERN_NONE) {
    silence();
  }
}

void Buzzer::silence() {
  this->activePattern = PATTERN_NONE;
  this->toneOn = false;
  noTone(this->pinBuzzer);
  digitalWrite(this->pinBuzzer, LOW);
  if (this->pinLED != -1) {
    digitalWrite(this->pinLED, HIGH);
  }
}

void Buzzer::update() {
  unsigned long now = millis();

  switch (this->activePattern) {
    case PATTERN_NONE:
      return;

    case PATTERN_WARNING: {
      // 200ms ON @ A5, 600ms OFF
      unsigned long interval = this->toneOn ? 200UL : 600UL;
      if (this->lastStepMs == 0 || (now - this->lastStepMs >= interval)) {
        this->lastStepMs = now;
        this->toneOn = !this->toneOn;
        if (this->toneOn) {
          tone(this->pinBuzzer, NOTE_A5);
          if (this->pinLED != -1) digitalWrite(this->pinLED, LOW);
        } else {
          noTone(this->pinBuzzer);
          if (this->pinLED != -1) digitalWrite(this->pinLED, HIGH);
        }
      }
      break;
    }

    case PATTERN_CRITICAL: {
      // Fast two-tone siren every 150 ms
      if (this->lastStepMs == 0 || (now - this->lastStepMs >= 150UL)) {
        this->lastStepMs = now;
        this->stepIndex = (this->stepIndex + 1) % 4;
        int freq = (this->stepIndex % 2 == 0) ? NOTE_C6 : NOTE_G5;
        tone(this->pinBuzzer, freq);
        if (this->pinLED != -1) {
          digitalWrite(this->pinLED, (this->stepIndex % 2 == 0) ? LOW : HIGH);
        }
      }
      break;
    }

    case PATTERN_PEER_ALERT: {
      // Double chirp: 120ms ON, 100ms OFF, 120ms ON, 900ms OFF
      static const unsigned long durations[4] = {120, 100, 120, 900};
      if (this->lastStepMs == 0 || (now - this->lastStepMs >= durations[this->stepIndex])) {
        if (this->lastStepMs != 0) {
          this->stepIndex = (this->stepIndex + 1) % 4;
        }
        this->lastStepMs = now;
        bool on = (this->stepIndex == 0 || this->stepIndex == 2);
        if (on) {
          tone(this->pinBuzzer, NOTE_E6);
          if (this->pinLED != -1) digitalWrite(this->pinLED, LOW);
        } else {
          noTone(this->pinBuzzer);
          if (this->pinLED != -1) digitalWrite(this->pinLED, HIGH);
        }
      }
      break;
    }

    case PATTERN_ACK_CHIRP: {
      if (this->lastStepMs == 0) {
        this->lastStepMs = now;
        tone(this->pinBuzzer, NOTE_C6);
      } else if (now - this->lastStepMs >= 80UL) {
        silence();
      }
      break;
    }
  }
}

void Buzzer::begin(int pause) {
  this->pause = pause;
}

void Buzzer::end(int pause) {
  delay(pause);
}

void Buzzer::sound(int note, int duration) {
  if (this->pinLED != -1) digitalWrite(this->pinLED, LOW);
  if (note > 0) tone(this->pinBuzzer, note);
  delay(duration);
  if (this->pinLED != -1) digitalWrite(this->pinLED, HIGH);
  noTone(this->pinBuzzer);
  if (this->pause > 0) {
    delay((duration * this->pause) / 100);
  }
  yield();
}