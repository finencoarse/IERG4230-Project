#include "MEMS3AXIS.h"
#include <Wire.h>

#define LIS3DSH_ADDR_SEL_HIGH 0x1D
#define LIS3DSH_ADDR_SEL_LOW  0x1E
#define I2C_TIMEOUT_MS        15UL
#define I2C_MAX_RETRIES       5

LIS3DSH::LIS3DSH() {
  I2CAddr = LIS3DSH_ADDR_SEL_HIGH;
  mgPerDigit = 0.24f; // Matches +/- 8g default below (Table 3)
}

uint8_t LIS3DSH::setSELState(uint8_t SELState) {
  if (0 == SELState) {
    I2CAddr = LIS3DSH_ADDR_SEL_LOW;
  } else {
    I2CAddr = LIS3DSH_ADDR_SEL_HIGH;
  }
  return 0;
}

bool LIS3DSH::writeReg(const uint8_t reg, const uint8_t value) {
  for (int attempt = 0; attempt < I2C_MAX_RETRIES; attempt++) {
    Wire.beginTransmission(I2CAddr);
    Wire.write(reg);
    Wire.write(value);
    uint8_t error = Wire.endTransmission();
    if (error == 0) {
      return true;
    }
    yield();
    delay(2);
  }
  return false;
}

bool LIS3DSH::readReg(const uint8_t reg, uint8_t *value) {
  if (value == NULL) return false;
  Wire.beginTransmission(I2CAddr);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) return false;

  Wire.requestFrom((uint8_t)I2CAddr, (uint8_t)1);
  unsigned long start = millis();
  while (!Wire.available()) {
    if (millis() - start >= I2C_TIMEOUT_MS) return false;
    yield();
  }
  *value = Wire.read();
  return true;
}

uint8_t LIS3DSH::readWhoAmI(void) {
  uint8_t id = 0;
  readReg(LIS3DSH_WHO_AM_I, &id);
  return id;
}

bool LIS3DSH::enableDefault(void) {
  bool ok = true;
  // CTRL_REG4: 0x6F = 100 Hz ODR (0110), BDU enabled (1), XYZ enabled (111)
  ok &= writeReg(LIS3DSH_CTRL_REG4, 0x6F);
  // CTRL_REG5: 0x58 = 200 Hz anti-alias filter (01), +/-8g full-scale (011), normal mode (00), 4-wire SPI (0)
  ok &= writeReg(LIS3DSH_CTRL_REG5, 0x58);
  mgPerDigit = 0.24f;
  // Bypass FIFO
  ok &= writeReg(LIS3DSH_FIFO_CTRL_REG, 0x00);
  // CTRL_REG6: ADD_INC enabled (0x10)
  ok &= writeReg(LIS3DSH_CTRL_REG6, 0x10);
  return ok;
}

bool LIS3DSH::readAccel(int16_t *pX, int16_t *pY, int16_t *pZ) {
  if ((NULL == pX) || (NULL == pY) || (NULL == pZ)) return false;

  Wire.beginTransmission(I2CAddr);
  Wire.write(LIS3DSH_OUT_X_L | (1 << 7)); // Auto-increment address
  if (Wire.endTransmission() != 0) return false;

  uint8_t received = Wire.requestFrom((uint8_t)I2CAddr, (uint8_t)6);
  unsigned long start = millis();
  while (Wire.available() < 6) {
    if (millis() - start >= I2C_TIMEOUT_MS || received == 0) {
      return false;
    }
    yield();
  }

  uint8_t xla = Wire.read();
  uint8_t xha = Wire.read();
  uint8_t yla = Wire.read();
  uint8_t yha = Wire.read();
  uint8_t zla = Wire.read();
  uint8_t zha = Wire.read();

  *pX = (int16_t)((xha << 8) | xla);
  *pY = (int16_t)((yha << 8) | yla);
  *pZ = (int16_t)((zha << 8) | zla);
  return true;
}

bool LIS3DSH::readAccelG(float *gX, float *gY, float *gZ) {
  int16_t rx, ry, rz;
  if (!readAccel(&rx, &ry, &rz)) return false;
  float scale = mgPerDigit / 1000.0f;
  if (gX) *gX = (float)rx * scale;
  if (gY) *gY = (float)ry * scale;
  if (gZ) *gZ = (float)rz * scale;
  return true;
}

bool LIS3DSH::readTemperature(int8_t *pTemperature) {
  uint8_t val = 0;
  if (NULL == pTemperature) return false;
  if (!readReg(LIS3DSH_OUT_TEMP, &val)) return false;
  *pTemperature = (int8_t)val;
  return true;
}

bool LIS3DSH::setFullScaleRange(const uint8_t FullScaleRange) {
  uint8_t regVal = 0;
  if (!readReg(LIS3DSH_CTRL_REG5, &regVal)) return false;
  regVal &= ~(0x38);
  regVal |= ((FullScaleRange & 0x07) << 3);
  if (!writeReg(LIS3DSH_CTRL_REG5, regVal)) return false;

  switch (FullScaleRange & 0x07) {
    case 0: mgPerDigit = 0.06f; break; // +/- 2g
    case 1: mgPerDigit = 0.12f; break; // +/- 4g
    case 2: mgPerDigit = 0.18f; break; // +/- 6g
    case 3: mgPerDigit = 0.24f; break; // +/- 8g
    case 4: mgPerDigit = 0.73f; break; // +/- 16g
    default: mgPerDigit = 0.24f; break;
  }
  return true;
}

bool LIS3DSH::setBandwidth(const uint8_t Bandwidth) {
  uint8_t regVal = 0;
  if (!readReg(LIS3DSH_CTRL_REG5, &regVal)) return false;
  regVal &= ~(0xC0);
  regVal |= ((Bandwidth & 0x03) << 6);
  return writeReg(LIS3DSH_CTRL_REG5, regVal);
}

bool LIS3DSH::setOutputDataRate(const uint8_t DataRate) {
  uint8_t regVal = 0;
  if (!readReg(LIS3DSH_CTRL_REG4, &regVal)) return false;
  regVal &= ~(0xF0);
  regVal |= ((DataRate & 0x0F) << 4);
  return writeReg(LIS3DSH_CTRL_REG4, regVal);
}