#ifndef LADDER_WEB_H
#define LADDER_WEB_H

#include <Arduino.h>
#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include "Config.h"
#include "LadderSensors.h"
#include "AlarmManager.h"
#include "DataLogger.h"

// In-RAM event ring per simulated ladder (never written to flash)
#define PEER_LOG_MAX 16

struct GasSimData {
  float smokePpm;
  float co2Ppm;
  float aqi;
  bool hazard;
};

// A simulated ladder: all component values are editable from the web UI.
// Values live in RAM only - rebooting restores the defaults below.
struct PeerLadder {
  const char *id;
  float lat;
  float lng;
  float smokePpm;
  float co2Ppm;
  float aqi;
  float weightLeftG;
  float weightRightG;
  float tiltDeg;
  float heightCm;
  bool  alertSent;
};

struct MiniEvent {
  unsigned long up;        // millis() when the status changed
  char          code[20];  // derived status string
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
    void handleApiPeer();          // GET + POST /api/peer?id=...
    void handleApiLog();
    void handleApiLogClear();

    void evaluateFireSpread(float &fireLat, float &fireLng, String &spreadDir);

    bool requireAuth();
    bool requireCsrf();
#if SECURITY_PROXY_PY
    void handleProxyRequest();
    bool proxyToPython(bool setCsrfCookie);
#endif
    int         peerIndexFromArg();
    const char *peerStatus(const PeerLadder &p);
    void        peerPushLog(int idx, const char *code);
    String      peerJson(int idx, bool withLog);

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
    char csrfToken[33];

    MiniEvent   peerEv[2][PEER_LOG_MAX];
    uint8_t     peerEvHead[2];
    uint8_t     peerEvCount[2];
    const char *peerLastCode[2];
};

#endif
