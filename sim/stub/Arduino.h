// Minimal Arduino stand-in for host tests. Only what LadderSensors.cpp touches.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <math.h>

typedef uint8_t byte;
#define F(x) x
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2

void pinMode(uint8_t pin, uint8_t mode);
void digitalWrite(uint8_t pin, uint8_t val);
int  digitalRead(uint8_t pin);
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
unsigned long millis(void);
unsigned long micros(void);
unsigned long pulseIn(uint8_t pin, uint8_t state, unsigned long timeout);

struct SerialStub {
  void begin(long) {}
  void print(const char *) {}
  void println(const char *) {}
  void println() {}
  template <typename T> void print(T) {}
  template <typename T> void println(T) {}
  template <typename... A> int printf(const char *, A...) { return 0; }
};
extern SerialStub Serial;
