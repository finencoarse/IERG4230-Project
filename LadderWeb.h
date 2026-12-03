#ifndef LADDER_WEB_H
#define LADDER_WEB_H

#include <Arduino.h>
#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include "Config.h"
#include "LadderSensors.h"
#include "AlarmManager.h"
#include "DataLogger.h"

struct GasSimData {
  float smokePpm;
  float co2Ppm;
  float aqi;
  bool hazard;
};

struct PeerLadder {
  const char *id;
  float lat;
  float lng;
  float smokePpm;
  float co2Ppm;
  float aqi;
  bool alertSent;
};

class LadderWeb {
  public:
    LadderWeb(LadderSensors &sensors, AlarmManager &alarms, DataLogger &history);
    void begin();
    void update();

    String getIpString() const;
    bool isGasHazard() const { return gas1.hazard; }
    bool isPeerAlert() const { return incomingPeerAlert; }

  private:
    void handleDashboard();
    void handleApiStatus();
    void handleApiAck();
    void handleApiTare();
    void handleApiGas();
    void handleApiPeerAlert();
    void handleApiLog();
    void handleApiLogClear();

    void evaluateFireSpread(float &fireLat, float &fireLng, String &spreadDir);

    ESP8266WebServer server;
    LadderSensors &sensors;
    AlarmManager &alarms;
    DataLogger &history;

    GasSimData gas1;
    PeerLadder peers[2];
    bool incomingPeerAlert;
    float prevFireLat;
    float prevFireLng;
    bool hasPrevFire;
    String ipStr;
};

#endif