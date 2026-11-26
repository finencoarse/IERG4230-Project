#ifndef Weight_h
#define Weight_h

#include "Arduino.h"

class HX711 {
  private:
    byte PD_SCK;
    byte DOUT;
    byte GAIN;
    long OFFSET;
    float SCALE;

  public:
    HX711(byte dout, byte pd_sck, byte gain = 128);
    virtual ~HX711();

    bool is_ready();
    void set_gain(byte gain = 128);
    // Changes GAIN pulse count for subsequent read() without blocking
    void set_gain_nonblocking(byte gain = 128);

    long read();
    bool read_nonblocking(long &outVal);
    long read_average(byte times = 10);
    double get_value(byte times = 1);
    float get_units(byte times = 1);
    void tare(byte times = 10);
    void set_scale(float scale = 1.f);
    float get_scale();
    void set_offset(long offset = 0);
    long get_offset();
    void power_down();
    void power_up();
};

#endif