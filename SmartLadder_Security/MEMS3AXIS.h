#ifndef MEMS3AXIS_h
#define MEMS3AXIS_h

#include <Arduino.h>

#define LIS3DSH_WHO_AM_I     0x0F
#define LIS3DSH_CTRL_REG3    0x23
#define LIS3DSH_CTRL_REG4    0x20
#define LIS3DSH_CTRL_REG5    0x24
#define LIS3DSH_CTRL_REG6    0x25
#define LIS3DSH_OUT_TEMP     0x0C

#define LIS3DSH_OUT_X_L      0x28
#define LIS3DSH_OUT_X_H      0x29
#define LIS3DSH_OUT_Y_L      0x2A
#define LIS3DSH_OUT_Y_H      0x2B
#define LIS3DSH_OUT_Z_L      0x2C
#define LIS3DSH_OUT_Z_H      0x2D

#define LIS3DSH_FIFO_CTRL_REG 0x2E

class LIS3DSH {
  public:
    LIS3DSH();
    uint8_t setSELState(uint8_t SELState);
    bool enableDefault(void);
    bool readAccel(int16_t *pX, int16_t *pY, int16_t *pZ);
    bool readAccelG(float *gX, float *gY, float *gZ);
    bool readTemperature(int8_t *pTemperature);
    bool setFullScaleRange(const uint8_t FullScaleRange);
    bool setBandwidth(const uint8_t Bandwidth);
    bool setOutputDataRate(const uint8_t DataRate);
    uint8_t readWhoAmI(void);

  protected:
    bool writeReg(const uint8_t reg, const uint8_t value);
    bool readReg(const uint8_t reg, uint8_t *value);

  protected:
    int I2CAddr;
    float mgPerDigit;
};

#endif