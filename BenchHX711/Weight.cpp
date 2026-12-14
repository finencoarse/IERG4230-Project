#include "Weight.h"

HX711::HX711(byte dout, byte pd_sck, byte gain) {
  PD_SCK = pd_sck;
  DOUT = dout;
  OFFSET = 0;
  SCALE = 1.0f;

  pinMode(PD_SCK, OUTPUT);
  pinMode(DOUT, INPUT);
  digitalWrite(PD_SCK, LOW);

  set_gain_nonblocking(gain);
}

HX711::~HX711() {}

bool HX711::is_ready() {
  return digitalRead(DOUT) == LOW;
}

void HX711::set_gain_nonblocking(byte gain) {
  switch (gain) {
    case 128: GAIN = 1; break; // Channel A, gain 128 (25 pulses)
    case 64:  GAIN = 3; break; // Channel A, gain 64  (27 pulses)
    case 32:  GAIN = 2; break; // Channel B, gain 32  (26 pulses)
    default:  GAIN = 1; break;
  }
  digitalWrite(PD_SCK, LOW);
}

void HX711::set_gain(byte gain) {
  set_gain_nonblocking(gain);
  unsigned long start = millis();
  while (!is_ready()) {
    if (millis() - start > 500UL) return; // Timeout protection
    yield();
  }
  read();
}

long HX711::read() {
  unsigned long start = millis();
  while (!is_ready()) {
    if (millis() - start > 500UL) return 0; // Timeout protection
    yield();
  }

  byte data[3] = {0};
  byte filler = 0x00;

  // Disable interrupts briefly during bit-bang so Wi-Fi ISRs cannot stretch
  // PD_SCK HIGH > 60 us (which would put HX711 into power-down mode).
  noInterrupts();
  for (int b = 2; b >= 0; b--) {
    byte val = 0;
    for (int bit = 7; bit >= 0; bit--) {
      digitalWrite(PD_SCK, HIGH);
      delayMicroseconds(1);
      if (digitalRead(DOUT)) {
        val |= (1 << bit);
      }
      digitalWrite(PD_SCK, LOW);
      delayMicroseconds(1);
    }
    data[b] = val;
  }

  for (unsigned int i = 0; i < GAIN; i++) {
    digitalWrite(PD_SCK, HIGH);
    delayMicroseconds(1);
    digitalWrite(PD_SCK, LOW);
    delayMicroseconds(1);
  }
  interrupts();

  data[2] = ~data[2];
  data[1] = ~data[1];
  data[0] = ~data[0];

  if (data[2] & 0x80) {
    filler = 0xFF;
  } else if ((0x7F == data[2]) && (0xFF == data[1]) && (0xFF == data[0])) {
    filler = 0xFF;
  } else {
    filler = 0x00;
  }

  unsigned long value = ((unsigned long)filler << 24)
                      | ((unsigned long)data[2] << 16)
                      | ((unsigned long)data[1] << 8)
                      | ((unsigned long)data[0]);

  return static_cast<long>(++value);
}

bool HX711::read_nonblocking(long &outVal) {
  if (!is_ready()) return false;
  outVal = read();
  return true;
}

long HX711::read_average(byte times) {
  if (times == 0) times = 1;
  long long sum = 0;
  for (byte i = 0; i < times; i++) {
    sum += read();
    yield();
  }
  return (long)(sum / times);
}

double HX711::get_value(byte times) {
  return (double)read_average(times) - (double)OFFSET;
}

float HX711::get_units(byte times) {
  return (float)(get_value(times) / SCALE);
}

void HX711::tare(byte times) {
  long sum = read_average(times);
  set_offset(sum);
}

void HX711::set_scale(float scale) { SCALE = scale; }
float HX711::get_scale() { return SCALE; }
void HX711::set_offset(long offset) { OFFSET = offset; }
long HX711::get_offset() { return OFFSET; }

void HX711::power_down() {
  digitalWrite(PD_SCK, LOW);
  digitalWrite(PD_SCK, HIGH);
}

void HX711::power_up() {
  digitalWrite(PD_SCK, LOW);
}