#include "LadderWeb.h"
#include <math.h>

static const char DASHBOARD_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Ladder IoT Monitor</title>
<style>
  body{font-family:Arial,sans-serif;background:#111827;color:#f3f4f6;margin:0;padding:16px;}
  h2{margin:0 0 12px;color:#38bdf8;}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;}
  .card{background:#1f2937;border-radius:10px;padding:14px;border:1px solid #374151;}
  .val{font-size:1.4em;font-weight:bold;color:#fff;}
  .safe{color:#34d399;} .warn{color:#fbbf24;} .crit{color:#f87171;}
  .banner{padding:12px;border-radius:8px;margin-bottom:12px;font-weight:bold;display:none;}
  button{background:#2563eb;color:#fff;border:none;padding:9px 14px;border-radius:6px;cursor:pointer;margin:4px 4px 0 0;}
  button.red{background:#dc2626;} button.amber{background:#d97706;}
  input{width:70px;padding:4px;border-radius:4px;border:1px solid #4b5563;background:#111827;color:#fff;}
  canvas{width:100%;height:200px;background:#0f172a;border-radius:8px;border:1px solid #334155;}
</style>
</head>
<body>
  <h2>Smart Ladder Control & Fleet Map</h2>
  <div id="escBanner" class="banner" style="background:#7f1d1d;color:#fecaca;"></div>
  <div class="grid">
    <div class="card">
      <div><b>Ladder Status:</b> <span id="almTxt" class="val safe">OK</span></div>
      <div style="margin-top:6px;">Acked: <span id="ackTxt">No</span> | Escalated: <span id="escTxt">No</span></div>
      <div style="margin-top:8px;">
        <button onclick="postCmd('/api/ack')">Acknowledge / Mute</button>
        <button class="amber" onclick="postCmd('/api/tare')">Tare Scale</button>
        <button class="red" onclick="postCmd('/api/peer_alert?clear=1')">Clear Peer Alert</button>
      </div>
    </div>

    <div class="card">
      <b>Load Cells (Weight)</b>
      <div>Left: <span id="wL" class="val">0</span> g | Right: <span id="wR" class="val">0</span> g</div>
      <div>Total: <span id="wT">0</span> g | Imbalance: <span id="wImb">0</span>%</div>
      <div id="wFlags" class="warn"></div>
    </div>

    <div class="card">
      <b>Tilt, Height & Fall (LIS3DSH + HC-SR04)</b>
      <div>Rail Tilt: <span id="tilt" class="val">0</span>&deg; | |a|: <span id="amag">1.0</span>g</div>
      <div>Height: <span id="hCm" class="val">--</span> cm</div>
      <div id="hFlags" class="crit"></div>
    </div>

    <div class="card">
      <b>Gas Simulation (PPT / Demo Control)</b>
      <div>L1 Smoke: <input id="s1" type="number" value="10"> CO2: <input id="c1" type="number" value="420"></div>
      <div>L2 Smoke: <input id="s2" type="number" value="15"> CO2: <input id="c2" type="number" value="430"></div>
      <div>L3 Smoke: <input id="s3" type="number" value="12"> CO2: <input id="c3" type="number" value="410"></div>
      <button class="red" onclick="sendGas()">Update Gas / Simulate Fire</button>
      <button onclick="presetFire()">Preset Fire Spread</button>
    </div>

    <div class="card" style="grid-column:1/-1;">
      <b>Event Log (persisted on flash)</b>
      <div id="logMeta" style="color:#94a3b8;font-size:.85em;margin:4px 0;">loading...</div>
      <pre id="logTxt" style="max-height:210px;overflow:auto;font-family:Consolas,monospace;font-size:.8em;line-height:1.6;margin:0;color:#cbd5e1;white-space:pre;"></pre>
      <button class="red" onclick="clearLog()">Clear Log</button>
    </div>
  </div>

  <div class="card" style="margin-top:12px;">
    <b>Multi-Ladder GPS & Fire Spread Vector</b>
    <div id="fireInfo" style="margin:6px 0;">Fire Est: None | Spread: Stable</div>
    <canvas id="map" width="600" height="200"></canvas>
  </div>

<script>
async function postCmd(url){ await fetch(url,{method:'POST'}); poll(); }
function presetFire(){
  document.getElementById('s1').value=450; document.getElementById('c1').value=1800;
  document.getElementById('s2').value=180; document.getElementById('c2').value=900;
  document.getElementById('s3').value=40;  document.getElementById('c3').value=500;
  sendGas();
}
async function sendGas(){
  const q = `s1=${s1.value}&c1=${c1.value}&s2=${s2.value}&c2=${c2.value}&s3=${s3.value}&c3=${c3.value}`;
  await fetch('/api/gas?'+q,{method:'POST'});
  poll();
}
function drawMap(d){
  const cv=document.getElementById('map'), ctx=cv.getContext('2d');
  ctx.clearRect(0,0,cv.width,cv.height);
  const toXY=(lat,lng)=>[((lng-114.2055)/0.0035)*cv.width, cv.height-((lat-22.4188)/0.0020)*cv.height];
  const nodes=[
    {id:d.id, lat:d.lat, lng:d.lng, color:d.alarm.active?'#f87171':'#34d399'},
    ...d.peers.map(p=>({id:p.id, lat:p.lat, lng:p.lng, color:p.alert?'#fbbf24':'#38bdf8'}))
  ];
  nodes.forEach(n=>{
    const [x,y]=toXY(n.lat,n.lng);
    ctx.fillStyle=n.color; ctx.beginPath(); ctx.arc(x,y,8,0,6.28); ctx.fill();
    ctx.fillStyle='#fff'; ctx.fillText(n.id,x+12,y+4);
  });
  if(d.fire.active){
    const [fx,fy]=toXY(d.fire.lat,d.fire.lng);
    ctx.strokeStyle='#ef4444'; ctx.lineWidth=3;
    ctx.beginPath(); ctx.arc(fx,fy,14,0,6.28); ctx.stroke();
    ctx.fillStyle='#fca5a5'; ctx.fillText('FIRE EST ('+d.fire.spread+')',fx+16,fy-6);
  }
}
async function poll(){
  try{
    const r=await fetch('/api/status'); const d=await r.json();
    const alm=document.getElementById('almTxt');
    alm.textContent=d.alarm.code;
    alm.className='val '+(d.alarm.active?(d.alarm.escalated?'crit':'warn'):'safe');
    ackTxt.textContent=d.alarm.acked?'Yes':'No';
    escTxt.textContent=d.alarm.escalated?'YES':'No';
    const b=document.getElementById('escBanner');
    if(d.alarm.escalated){ b.style.display='block'; b.textContent='EMERGENCY ESCALATION: '+d.id+' UNACKNOWLEDGED ('+d.alarm.code+') — PEER LADDERS ALERTED!'; }
    else if(d.alarm.active){ b.style.display='block'; b.textContent='ACTIVE ALERT: '+d.alarm.code; }
    else { b.style.display='none'; }

    wL.textContent=d.weight.left_g.toFixed(0);
    wR.textContent=d.weight.right_g.toFixed(0);
    wT.textContent=d.weight.total_g.toFixed(0);
    wImb.textContent=d.weight.imb_pct.toFixed(1);
    wFlags.textContent=(d.weight.overload?'OVERLOAD ':'')+(d.weight.unbalance?'UNBALANCE':'');

    tilt.textContent=d.height.tilt_deg.toFixed(1);
    amag.textContent=d.height.accel_g.toFixed(2);
    hCm.textContent=d.height.valid?d.height.cm.toFixed(1):'--';
    hFlags.textContent=(d.height.fall?'FALL DETECTED! ':'')+(d.height.tilt_unbal?'RAIL TILT UNBALANCE':'');

    fireInfo.textContent=d.fire.active?`Fire Est: (${d.fire.lat.toFixed(5)}, ${d.fire.lng.toFixed(5)}) | Spread: ${d.fire.spread}`:'Fire Est: None | Spread: Normal';
    drawMap(d);
  }catch(e){}
}
function fmtTs(ts, up){
  const p2=n=>String(n).padStart(2,'0');
  if(ts>0){ const d=new Date(ts*1000);
    return p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes())+':'+p2(d.getSeconds()); }
  return 'up '+p2(Math.floor(up/3600000))+':'+p2(Math.floor(up/60000)%60)+':'+p2(Math.floor(up/1000)%60);
}
async function loadLog(){
  try{
    const r=await fetch('/api/log?n=30');
    const d=await r.json();
    logMeta.textContent=d.count+' events stored on flash';
    logTxt.textContent = d.events.length
      ? d.events.slice().reverse().map(e=>
          fmtTs(e.ts,e.up)+'  '+e.c.padEnd(18)+
          'w='+String(e.w).padStart(5)+'g  tilt='+String(e.tilt).padStart(4)+'d  h='+String(e.h).padStart(5)+'cm'
          +(e.esc?'  [ESCALATED]':'')+(e.ack?'  [ACK]':'')).join('\n')
      : '(no events yet)';
  }catch(e){}
}
async function clearLog(){ await fetch('/api/log/clear',{method:'POST'}); loadLog(); }
setInterval(loadLog,5000); loadLog();
setInterval(poll,1000); poll();
</script>
</body>
</html>
)rawliteral";

LadderWeb::LadderWeb(LadderSensors &s, AlarmManager &a, DataLogger &h)
  : server(80), sensors(s), alarms(a), history(h),
    incomingPeerAlert(false), prevFireLat(0), prevFireLng(0), hasPrevFire(false) {
  gas1 = {10.0f, 420.0f, 20.0f, false};
  peers[0] = {"LADDER-02", 22.4201f, 114.2076f, 15.0f, 430.0f, 25.0f, false};
  peers[1] = {"LADDER-03", 22.4191f, 114.2082f, 12.0f, 410.0f, 20.0f, false};
}

void LadderWeb::begin() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_STA_SSID, WIFI_STA_PASS);
  Serial.print(F("Connecting WiFi"));

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start < WIFI_CONNECT_TIMEOUT_MS)) {
    delay(250);
    Serial.print(F("."));
    yield();
  }

  if (WiFi.status() == WL_CONNECTED) {
    ipStr = WiFi.localIP().toString();
    Serial.print(F("\nConnected! IP: "));
    Serial.println(ipStr);
  } else {
    WiFi.mode(WIFI_AP);
    WiFi.softAP(WIFI_AP_SSID, WIFI_AP_PASS);
    ipStr = WiFi.softAPIP().toString();
    Serial.print(F("\nSTA failed, SoftAP started: "));
    Serial.println(ipStr);
  }

  server.on("/", HTTP_GET, [this]() { handleDashboard(); });
  server.on("/api/status", HTTP_GET, [this]() { handleApiStatus(); });
  server.on("/api/ack", HTTP_POST, [this]() { handleApiAck(); });
  server.on("/api/tare", HTTP_POST, [this]() { handleApiTare(); });
  server.on("/api/gas", HTTP_POST, [this]() { handleApiGas(); });
  server.on("/api/peer_alert", HTTP_POST, [this]() { handleApiPeerAlert(); });
  server.on("/api/log", HTTP_GET, [this]() { handleApiLog(); });            // NEW
  server.on("/api/log/clear", HTTP_POST, [this]() { handleApiLogClear(); }); // NEW

  server.begin();
}

void LadderWeb::update() {
  server.handleClient();

  // Propagate escalated alarms or gas hazards to simulated peer ladders
  const AlarmState &st = alarms.getState();
  bool alertPeers = st.escalated || gas1.hazard;
  peers[0].alertSent = alertPeers;
  peers[1].alertSent = alertPeers;
}

String LadderWeb::getIpString() const {
  return ipStr;
}

void LadderWeb::handleDashboard() {
  server.send_P(200, "text/html", DASHBOARD_HTML);
}

void LadderWeb::handleApiAck() {
  alarms.acknowledge();
  sensors.clearFallLatch();
  server.send(200, "application/json", "{\"ok\":true}");
}

void LadderWeb::handleApiTare() {
  sensors.tareWeights();
  server.send(200, "application/json", "{\"ok\":true}");
}

void LadderWeb::handleApiGas() {
  if (server.hasArg("s1")) gas1.smokePpm = server.arg("s1").toFloat();
  if (server.hasArg("c1")) gas1.co2Ppm = server.arg("c1").toFloat();
  if (server.hasArg("s2")) peers[0].smokePpm = server.arg("s2").toFloat();
  if (server.hasArg("c2")) peers[0].co2Ppm = server.arg("c2").toFloat();
  if (server.hasArg("s3")) peers[1].smokePpm = server.arg("s3").toFloat();
  if (server.hasArg("c3")) peers[1].co2Ppm = server.arg("c3").toFloat();

  gas1.aqi = gas1.smokePpm * 0.5f + (gas1.co2Ppm - 400.0f) * 0.1f;
  gas1.hazard = (gas1.smokePpm > 200.0f || gas1.co2Ppm > 1200.0f);

  // If peer ladder detects fire, trigger incoming peer alert on this ladder
  if (peers[0].smokePpm > 200.0f || peers[1].smokePpm > 200.0f) {
    incomingPeerAlert = true;
  }
  server.send(200, "application/json", "{\"ok\":true}");
}

void LadderWeb::handleApiPeerAlert() {
  if (server.hasArg("clear")) {
    incomingPeerAlert = false;
  } else {
    incomingPeerAlert = true;
  }
  server.send(200, "application/json", "{\"ok\":true}");
}

// NEW: return the newest N persistent events
void LadderWeb::handleApiLog() {
  uint16_t n = LOG_TAIL_MAX;
  if (server.hasArg("n")) {
    long v = server.arg("n").toInt();
    if (v > 0 && v <= LOG_TAIL_MAX) n = (uint16_t)v;
  }
  String body = history.tailJson(n);
  server.send(200, "application/json",
              "{\"count\":" + String(history.eventCount()) +
              ",\"events\":" + body + "}");
}

// NEW: wipe the log file
void LadderWeb::handleApiLogClear() {
  bool ok = history.clear();
  server.send(200, "application/json", ok ? "{\"ok\":true}" : "{\"ok\":false}");
}

void LadderWeb::evaluateFireSpread(float &fireLat, float &fireLng, String &spreadDir) {
  float w1 = (gas1.smokePpm > 50.0f) ? gas1.smokePpm : 0.0f;
  float w2 = (peers[0].smokePpm > 50.0f) ? peers[0].smokePpm : 0.0f;
  float w3 = (peers[1].smokePpm > 50.0f) ? peers[1].smokePpm : 0.0f;
  float sum = w1 + w2 + w3;

  if (sum <= 0.0f) {
    fireLat = 0.0f;
    fireLng = 0.0f;
    spreadDir = F("None");
    hasPrevFire = false;
    return;
  }

  fireLat = (w1 * LADDER_LAT + w2 * peers[0].lat + w3 * peers[1].lat) / sum;
  fireLng = (w1 * LADDER_LNG + w2 * peers[0].lng + w3 * peers[1].lng) / sum;

  if (hasPrevFire) {
    float dLat = fireLat - prevFireLat;
    float dLng = fireLng - prevFireLng;
    if (fabsf(dLat) < 1e-6f && fabsf(dLng) < 1e-6f) {
      spreadDir = F("Stationary");
    } else {
      spreadDir = (dLat >= 0 ? "N" : "S");
      spreadDir += (dLng >= 0 ? "E" : "W");
    }
  } else {
    spreadDir = F("Initializing");
    hasPrevFire = true;
  }
  prevFireLat = fireLat;
  prevFireLng = fireLng;
}

void LadderWeb::handleApiStatus() {
  const SensorTelemetry &t = sensors.getTelemetry();
  const AlarmState &st = alarms.getState();
  float fLat = 0, fLng = 0;
  String spread;
  evaluateFireSpread(fLat, fLng, spread);

  String json = "{";
  json += "\"id\":\"" + String(LADDER_ID) + "\",";
  json += "\"lat\":" + String(LADDER_LAT, 5) + ",\"lng\":" + String(LADDER_LNG, 5) + ",";

  json += "\"weight\":{";
  json += "\"left_g\":" + String(t.weightLeftG, 1) + ",";
  json += "\"right_g\":" + String(t.weightRightG, 1) + ",";
  json += "\"total_g\":" + String(t.weightTotalG, 1) + ",";
  json += "\"imb_pct\":" + String(t.weightImbalancePct, 1) + ",";
  json += "\"unbalance\":" + String(t.weightUnbalance ? "true" : "false") + ",";
  json += "\"overload\":" + String(t.weightOverload ? "true" : "false") + "},";

  json += "\"height\":{";
  json += "\"tilt_deg\":" + String(t.tiltDeg, 1) + ",";
  json += "\"tilt_unbal\":" + String(t.heightTiltUnbalance ? "true" : "false") + ",";
  json += "\"cm\":" + String(t.heightCm, 1) + ",";
  json += "\"valid\":" + String(t.heightValid ? "true" : "false") + ",";
  json += "\"accel_g\":" + String(t.accelMagG, 2) + ",";
  json += "\"fall\":" + String(t.fallDetected ? "true" : "false") + "},";

  json += "\"alarm\":{";
  json += "\"code\":\"" + alarms.getCodeString() + "\",";
  json += "\"active\":" + String(st.active ? "true" : "false") + ",";
  json += "\"acked\":" + String(st.acknowledged ? "true" : "false") + ",";
  json += "\"escalated\":" + String(st.escalated ? "true" : "false") + "},";

  json += "\"fire\":{";
  json += "\"active\":" + String((fLat != 0.0f) ? "true" : "false") + ",";
  json += "\"lat\":" + String(fLat, 5) + ",\"lng\":" + String(fLng, 5) + ",";
  json += "\"spread\":\"" + spread + "\"},";

  json += "\"peers\":[";
  for (int i = 0; i < 2; i++) {
    json += "{\"id\":\"" + String(peers[i].id) + "\",";
    json += "\"lat\":" + String(peers[i].lat, 5) + ",\"lng\":" + String(peers[i].lng, 5) + ",";
    json += "\"alert\":" + String(peers[i].alertSent ? "true" : "false") + "}";
    if (i == 0) json += ",";
  }
  json += "]}";

  server.send(200, "application/json", json);
}