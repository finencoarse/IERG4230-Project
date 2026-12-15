#include "Config.h"

// This translation unit is ESP8266-only (WiFi + web server). The Nano build
// still has the file in the sketch folder, so it must compile to nothing.
#if BOARD_HAS_NETWORK

#include "LadderWeb.h"
#include <math.h>
#include <stdio.h>
#include <WiFiClient.h>

static const char DASHBOARD_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Ladder Fleet</title>
<style>
  body{font-family:system-ui,Arial,sans-serif;background:#0b1220;color:#f3f4f6;margin:0;padding:14px;}
  h2{margin:0;color:#38bdf8;font-size:1.15em;}
  .top{display:flex;align-items:center;gap:10px;margin-bottom:10px;flex-wrap:wrap;}
  .pill{padding:3px 10px;border-radius:99px;font-size:.78em;font-weight:700;}
  .ok{background:#064e3b;color:#6ee7b7;}
  .warn{background:#78350f;color:#fcd34d;}
  .crit{background:#7f1d1d;color:#fecaca;}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:10px;}
  .card{background:#131c2e;border:1px solid #24304a;border-radius:10px;padding:12px;}
  .card.link{cursor:pointer;transition:.15s;}
  .card.link:hover{border-color:#38bdf8;transform:translateY(-1px);}
  .k{color:#94a3b8;font-size:.76em;text-transform:uppercase;letter-spacing:.04em;}
  .row{display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-bottom:1px dashed #1e293b;font-size:.9em;}
  .row:last-child{border:0;}
  button{background:#2563eb;color:#fff;border:0;padding:8px 12px;border-radius:7px;cursor:pointer;margin:6px 6px 0 0;font-size:.88em;}
  button.red{background:#dc2626;} button.amber{background:#d97706;} button.ghost{background:#1e293b;}
  input{width:82px;padding:5px;border-radius:6px;border:1px solid #334155;background:#0b1220;color:#fff;text-align:right;}
  pre{font-family:Consolas,monospace;font-size:.78em;line-height:1.6;margin:0;color:#cbd5e1;max-height:240px;overflow:auto;white-space:pre;}
  .banner{padding:10px 12px;border-radius:8px;margin-bottom:10px;font-weight:700;display:none;font-size:.9em;}
  canvas{width:100%;height:190px;background:#0a1020;border-radius:8px;border:1px solid #24304a;}
  .hidden{display:none!important;}
  .fake{font-size:.74em;color:#64748b;}
</style>
</head>
<body>

<!-- ==================== VIEW 1: FLEET OVERVIEW ==================== -->
<div id="view-fleet">
  <div class="top">
    <h2>Smart Ladder Fleet</h2>
    <span id="fleetPill" class="pill ok">OK</span>
    <span class="fake" id="fleetSub"></span>
    <span class="fake" style="margin-left:auto;">web v3 &middot; 11-Dec-2026</span>
  </div>
  <div id="banner" class="banner"></div>
  <div class="grid" id="fleetCards"></div>

  <div class="card" style="margin-top:10px;">
    <b>Fleet Map &amp; Fire Estimate</b>
    <div id="fireInfo" class="fake" style="margin:6px 0;">Fire Est: None | Spread: Normal</div>
    <canvas id="map" width="640" height="190"></canvas>
  </div>

  <div class="card" style="margin-top:10px;">
    <b>Demo Controls</b>
    <div class="fake" style="margin:4px 0;">Ladder 1 = real sensors. Ladders 2-3 are simulated - open their dashboard to edit values.</div>
    <button class="red" onclick="presetFire()">Simulate Fire</button>
    <button class="ghost" onclick="postCmd('/api/gas?s1=10&c1=420&s2=15&c2=430&s3=12&c3=410')">Reset Gas</button>
    <button class="ghost" onclick="postCmd('/api/peer_alert?clear=1')">Clear Peer Alert</button>
  </div>
</div>

<!-- ==================== VIEW 2: LADDER DETAIL ==================== -->
<div id="view-detail" class="hidden">
  <div class="top">
    <button class="ghost" style="margin:0;" onclick="goFleet()">&larr; Fleet</button>
    <h2 id="dTitle">LADDER</h2>
    <span id="dPill" class="pill ok">OK</span>
    <span class="fake" style="margin-left:auto;">web v3 &middot; 11-Dec-2026</span>
  </div>
  <div class="fake" id="dKind" style="margin-bottom:8px;"></div>
  <div id="dActions"></div>
  <div class="grid" id="dCards" style="margin-top:8px;"></div>
  <div class="card" style="margin-top:10px;">
    <b>Event Log</b>
    <div class="fake" id="dLogMeta" style="margin:4px 0;"></div>
    <pre id="dLog"></pre>
    <button class="red hidden" id="dClearLog" onclick="clearLog()">Clear Log</button>
  </div>
</div>

<script>
function slCsrf(){
  var parts = document.cookie.split(';');
  for (var i = 0; i < parts.length; i++) {
    var p = parts[i].trim();
    if (p.indexOf('SL_CSRF=') === 0) return decodeURIComponent(p.substring(8));
  }
  return '';
}
(function(){
  var rawFetch = window.fetch.bind(window);
  window.fetch = function(url, opt){
    if (opt && String(opt.method || 'GET').toUpperCase() === 'POST') {
      var copy = Object.assign({}, opt);
      copy.headers = Object.assign({}, opt.headers || {}, {'X-CSRF-Token': slCsrf()});
      return rawFetch(url, copy);
    }
    return rawFetch(url, opt);
  };
})();
const REAL = 'LADDER-01';
let curId = null, mode = null, builtFor = null;
let lastFleetHtml = '', lastRealHtml = '';   // avoid needless DOM rebuilds

function $(id){ return document.getElementById(id); }
function pillClass(code){
  if (code === 'OK') return 'ok';
  if (code === 'FALL DETECTED' || code === 'GAS HAZARD' || code === 'OVERLOAD') return 'crit';
  return 'warn';
}
function fmtUp(ms){
  const s = Math.floor(ms/1000), p = n => String(n).padStart(2,'0');
  return p(Math.floor(s/3600)) + ':' + p(Math.floor(s/60)%60) + ':' + p(s%60);
}
function stamp(ts){
  const d = new Date(ts*1000), p = n => String(n).padStart(2,'0');
  return p(d.getMonth()+1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}
function stampOf(ev){ return ev.ts > 0 ? stamp(ev.ts) : 'up ' + fmtUp(ev.up); }
async function j(url, opt){ const r = await fetch(url, opt || {}); return r.json(); }
async function postCmd(url){ await fetch(url, {method:'POST'}); poll(); }

/* ---------------- routing ---------------- */
function route(){
  const m = location.hash.match(/^#\/ladder\/(.+)$/);
  if (m) openDetail(decodeURIComponent(m[1])); else openFleet();
}
window.addEventListener('hashchange', route);
function goFleet(){ location.hash = ''; }
function goDetail(id){ location.hash = '#/ladder/' + id; }

function openFleet(){
  curId = null;
  $('view-fleet').classList.remove('hidden');
  $('view-detail').classList.add('hidden');
  loadFleet();
}

/* ---------------- fleet overview ---------------- */
async function loadFleet(){
  let d; try { d = await j('/api/status'); } catch(e) { return; }

  const rows = [{
    id:d.id, real:true, code:d.alarm.code, total:d.weight.total_g,
    tilt:d.height.tilt_deg, h:d.height.cm, extra:d.height.accel_g.toFixed(2)+' g'
  }];
  d.peers.forEach(p => rows.push({
    id:p.id, real:false, code:p.status, total:p.total_g,
    tilt:p.tilt_deg, h:p.height_cm, extra:p.smoke+' / '+p.co2+' ppm'
  }));

  const rank = c => (c === 'FALL DETECTED' || c === 'GAS HAZARD' || c === 'OVERLOAD') ? 3 : (c === 'OK' ? 0 : 1);
  let worst = rows[0].code;
  rows.forEach(r => { if (rank(r.code) > rank(worst)) worst = r.code; });
  $('fleetPill').textContent = worst;
  $('fleetPill').className = 'pill ' + pillClass(worst);
  $('fleetSub').textContent = rows.length + ' ladders - tap a card to open';

  const b = $('banner');
  if (d.link && d.link.ok === false){
    b.style.display='block'; b.style.background='#1e293b'; b.style.color='#cbd5e1';
    b.textContent = 'NO DATA FROM THE NANO - I2C link down (SW66 up? ESP not flashed? wrong address?)';
  } else if (d.alarm.escalated){
    b.style.display='block'; b.style.background='#7f1d1d'; b.style.color='#fecaca';
    b.textContent = 'EMERGENCY ESCALATION: ' + d.id + ' unacknowledged (' + d.alarm.code + ') - peers alerted';
  } else if (d.alarm.active){
    b.style.display='block'; b.style.background='#78350f'; b.style.color='#fcd34d';
    b.textContent = 'ACTIVE ALERT: ' + d.id + ' - ' + d.alarm.code;
  } else { b.style.display='none'; }

  const fleetHtml = rows.map(r =>
    '<div class="card link" onclick="goDetail(\'' + r.id + '\')">' +
      '<div class="top" style="margin:0 0 6px;"><b>' + r.id + '</b>' +
        '<span class="pill ' + pillClass(r.code) + '">' + r.code + '</span></div>' +
      '<div class="row"><span class="k">Total weight</span><span>' + r.total.toFixed(0) + ' g</span></div>' +
      '<div class="row"><span class="k">Tilt</span><span>' + r.tilt.toFixed(1) + '&deg;</span></div>' +
      '<div class="row"><span class="k">Height</span><span>' + (r.h > 0 ? r.h.toFixed(0) + ' cm' : '--') + '</span></div>' +
      '<div class="row"><span class="k">' + (r.real ? 'Accel' : 'Smoke / CO2') + '</span><span>' + r.extra + '</span></div>' +
      '<div class="fake" style="margin-top:6px;">' + (r.real ? 'REAL sensors' : 'SIMULATED - editable') + ' &rarr; view</div>' +
    '</div>').join('');
  if (fleetHtml !== lastFleetHtml){ $('fleetCards').innerHTML = fleetHtml; lastFleetHtml = fleetHtml; }

  $('fireInfo').textContent = d.fire.active
    ? 'Fire Est: (' + d.fire.lat.toFixed(5) + ', ' + d.fire.lng.toFixed(5) + ') | Spread: ' + d.fire.spread
    : 'Fire Est: None | Spread: Normal';
  drawMap(d);
}

function drawMap(d){
  const cv = $('map'), ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, cv.width, cv.height);
  const toXY = (lat,lng) => [((lng-114.2055)/0.0035)*cv.width, cv.height-((lat-22.4188)/0.0020)*cv.height];
  const nodes = [{id:d.id, lat:d.lat, lng:d.lng, color:d.alarm.active ? '#f87171' : '#34d399'}];
  d.peers.forEach(p => nodes.push({id:p.id, lat:p.lat, lng:p.lng, color:p.alert ? '#fbbf24' : '#38bdf8'}));
  nodes.forEach(n => {
    const xy = toXY(n.lat, n.lng);
    ctx.fillStyle = n.color; ctx.beginPath(); ctx.arc(xy[0], xy[1], 8, 0, 6.28); ctx.fill();
    ctx.fillStyle = '#e2e8f0'; ctx.font = '12px sans-serif'; ctx.fillText(n.id, xy[0]+12, xy[1]+4);
  });
  if (d.fire.active){
    const f = toXY(d.fire.lat, d.fire.lng);
    ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(f[0], f[1], 14, 0, 6.28); ctx.stroke();
    ctx.fillStyle = '#fca5a5'; ctx.fillText('FIRE (' + d.fire.spread + ')', f[0]+16, f[1]-6);
  }
}

async function presetFire(){
  await fetch('/api/gas?s1=450&c1=1800&s2=180&c2=900&s3=40&c3=500', {method:'POST'});
  poll();
}

/* ---------------- ladder detail ---------------- */
function openDetail(id){
  curId = id;
  mode = (id === REAL) ? 'real' : 'fake';
  builtFor = null;
  $('view-fleet').classList.add('hidden');
  $('view-detail').classList.remove('hidden');
  $('dTitle').textContent = id;
  $('dKind').textContent = (mode === 'real')
    ? 'REAL LADDER - live sensor readings'
    : 'SIMULATED LADDER - editable values, RAM only (lost on reboot)';
  $('dClearLog').classList.toggle('hidden', mode !== 'real');
  loadDetail();
}

function loadDetail(){ if (!curId) return; return (mode === 'real') ? loadReal() : loadFake(); }
async function load(){ await poll(); }

/* ---- real ladder: every component + flash log ---- */
async function loadReal(){
  let d, lg;
  try { d = await j('/api/status'); } catch(e) { return; }
  const w = d.weight, t = d.height, a = d.alarm;

  $('dPill').textContent = a.code;
  $('dPill').className = 'pill ' + pillClass(a.code);
  $('dActions').innerHTML =
    '<button onclick="postCmd(\'/api/ack\')">Acknowledge / Mute</button>' +
    '<button class="amber" onclick="postCmd(\'/api/tare\')">Tare Scale</button>';

  const realHtml =
    '<div class="card"><b>Load Cells (HX711)</b>' +
      '<div class="row"><span class="k">Left</span><span>' + w.left_g.toFixed(1) + ' g</span></div>' +
      '<div class="row"><span class="k">Right</span><span>' + w.right_g.toFixed(1) + ' g</span></div>' +
      '<div class="row"><span class="k">Total</span><span>' + w.total_g.toFixed(1) + ' g</span></div>' +
      '<div class="row"><span class="k">Imbalance</span><span>' + w.imb_pct.toFixed(1) + ' %' + (w.unbalance ? ' !' : '') + '</span></div>' +
      '<div class="row"><span class="k">Overload</span><span>' + (w.overload ? 'YES' : 'no') + '</span></div>' +
    '</div>' +
    '<div class="card"><b>Motion (3-axis analog)</b>' +
      '<div class="row"><span class="k">Tilt (primary)</span><span>' + t.tilt_deg.toFixed(1) + ' &deg;' + (t.tilt_unbal ? ' !' : '') + '</span></div>' +
      '<div class="row"><span class="k">Accel #1 roll / pitch</span><span>' + (t.imu1_ok ? t.roll1_deg.toFixed(1) + '&deg; / ' + t.pitch1_deg.toFixed(1) + '&deg;' : '--') + '</span></div>' +
      '<div class="row"><span class="k">Accel #2 roll / pitch</span><span>' + (t.imu2_ok ? t.roll2_deg.toFixed(1) + '&deg; / ' + t.pitch2_deg.toFixed(1) + '&deg;' : '--') + '</span></div>' +
      '<div class="row"><span class="k">|a| magnitude</span><span>' + t.accel_g.toFixed(2) + ' g</span></div>' +
      '<div class="row"><span class="k">Fall detected</span><span>' + (t.fall ? 'YES' : 'no') + '</span></div>' +
    '</div>' +
    '<div class="card"><b>Distance (HC-SR04)</b>' +
      '<div class="row"><span class="k">Height</span><span>' + (t.valid ? t.cm.toFixed(1) + ' cm' : '-- (no echo)') + '</span></div>' +
      '<div class="row"><span class="k">Reading valid</span><span>' + (t.valid ? 'yes' : 'no') + '</span></div>' +
    '</div>' +
    '<div class="card"><b>Alarm State</b>' +
      '<div class="row"><span class="k">Code</span><span>' + a.code + '</span></div>' +
      '<div class="row"><span class="k">Acknowledged</span><span>' + (a.acked ? 'yes' : 'no') + '</span></div>' +
      '<div class="row"><span class="k">Escalated</span><span>' + (a.escalated ? 'YES' : 'no') + '</span></div>' +
    '</div>';
  if (realHtml !== lastRealHtml){ $('dCards').innerHTML = realHtml; lastRealHtml = realHtml; }

  try { lg = await j('/api/log?n=20'); } catch(e) { lg = {count:0, events:[]}; }
  $('dLogMeta').textContent = lg.count + ' events stored on flash';
  $('dLog').textContent = lg.events.length
    ? lg.events.slice().reverse().map(ev =>
        stampOf(ev) + '  ' + ev.c.padEnd(16) +
        'w=' + String(ev.w).padStart(5) + 'g  tilt=' + String(ev.tilt).padStart(3) + 'd  h=' + String(ev.h).padStart(5) + 'cm' +
        (ev.esc ? '  [ESC]' : '') + (ev.ack ? '  [ACK]' : '')).join('\n')
    : '(no events yet)';
}

/* ---- fake ladder: editable components + RAM log ---- */
async function loadFake(){
  let d;
  try { d = await j('/api/peer?id=' + encodeURIComponent(curId)); }
  catch(e) {
    $('dLogMeta').textContent = 'cannot read /api/peer - this page needs the v2 firmware server';
    return;
  }

  $('dPill').textContent = d.status;
  $('dPill').className = 'pill ' + pillClass(d.status);
  $('dActions').innerHTML = '';

  if (builtFor !== curId){
    $('dCards').innerHTML =
      '<div class="card"><b>Editable Components</b>' +
        '<div class="row"><span class="k">Left load cell (g)</span><input id="f_wl" type="number" step="1" value="' + d.weight.left_g.toFixed(0) + '"></div>' +
        '<div class="row"><span class="k">Right load cell (g)</span><input id="f_wr" type="number" step="1" value="' + d.weight.right_g.toFixed(0) + '"></div>' +
        '<div class="row"><span class="k">Tilt (deg)</span><input id="f_tilt" type="number" step="1" value="' + d.tilt_deg.toFixed(0) + '"></div>' +
        '<div class="row"><span class="k">Height (cm)</span><input id="f_h" type="number" step="1" value="' + d.height_cm.toFixed(0) + '"></div>' +
        '<div class="row"><span class="k">Smoke (ppm)</span><input id="f_s" type="number" step="10" value="' + d.gas.smoke.toFixed(0) + '"></div>' +
        '<div class="row"><span class="k">CO2 (ppm)</span><input id="f_c" type="number" step="10" value="' + d.gas.co2.toFixed(0) + '"></div>' +
        '<button onclick="applyFake()">Apply</button>' +
        '<button class="ghost" onclick="resetFake()">Reset to defaults</button>' +
      '</div>' +
      '<div class="card"><b>Derived Values</b>' +
        '<div class="row"><span class="k">Total weight</span><span id="f_total">-</span></div>' +
        '<div class="row"><span class="k">Imbalance</span><span id="f_imb">-</span></div>' +
        '<div class="row"><span class="k">Status</span><span id="f_status">-</span></div>' +
        '<div class="row"><span class="k">Peers alerted</span><span id="f_alert">-</span></div>' +
      '</div>';
    builtFor = curId;
  }

  $('f_total').textContent = d.weight.total_g.toFixed(0) + ' g';
  $('f_imb').textContent = d.weight.imb_pct.toFixed(1) + ' %';
  $('f_status').textContent = d.status;
  $('f_alert').textContent = d.alert ? 'YES' : 'no';

  $('dLogMeta').textContent = d.log.length + ' events held in RAM (max 16)';
  $('dLog').textContent = d.log.length
    ? d.log.slice().reverse().map(ev =>
        'up ' + fmtUp(ev.up) + '  ' + ev.c).join('\n')
    : '(no events yet)';
}

async function applyFake(){
  const q = 'wl=' + (+$('f_wl').value) + '&wr=' + (+$('f_wr').value) +
            '&tilt=' + (+$('f_tilt').value) + '&h=' + (+$('f_h').value) +
            '&s=' + (+$('f_s').value) + '&c=' + (+$('f_c').value);
  $('dLogMeta').textContent = 'applying...';
  try {
    const r = await fetch('/api/peer?id=' + encodeURIComponent(curId) + '&' + q, {method:'POST'});
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    if (d && d.ok === false) throw new Error(d.err || 'server rejected the change');
    builtFor = null;
    await loadFake();
  } catch (err) {
    $('dLogMeta').textContent = 'apply failed: ' + err.message + ' - wrong URL or server has no /api/peer';
  }
}
async function resetFake(){
  await fetch('/api/peer?id=' + encodeURIComponent(curId) + '&reset=1', {method:'POST'});
  builtFor = null;
  loadFake();
}
async function clearLog(){ await fetch('/api/log/clear', {method:'POST'}); loadReal(); }

/* ---------------- poll loop ---------------- */
function poll(){
  if ($('view-fleet').classList.contains('hidden')) loadDetail();
  else loadFleet();
}
setInterval(poll, 1500);
route();
poll();
</script>
</body>
</html>
)rawliteral";

// =====================================================================
//  Construction / defaults
// =====================================================================
LadderWeb::LadderWeb(LadderSensors &s, AlarmManager &a, DataLogger &h)
  : server(80), sensors(s), alarms(a), history(h),
    incomingPeerAlert(false), prevFireLat(0), prevFireLng(0), hasPrevFire(false) {

  csrfToken[0] = '\0';

  gas1 = {10.0f, 420.0f, 20.0f, false};

  // Simulated ladders: constant defaults until someone edits them in the UI
  peers[0] = {"LADDER-02", 22.4201f, 114.2076f, 15.0f, 430.0f, 25.0f,
              120.0f, 118.0f, 2.0f, 180.0f, false};
  peers[1] = {"LADDER-03", 22.4191f, 114.2082f, 12.0f, 410.0f, 20.0f,
              90.0f, 95.0f, 1.0f, 150.0f, false};

  for (int i = 0; i < 2; i++) {
    peerEvHead[i] = 0;
    peerEvCount[i] = 0;
    peerLastCode[i] = "";
  }
}

// =====================================================================
//  WiFi + HTTP routes
// =====================================================================
void LadderWeb::begin() {
#if SECURITY_USE_STA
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
    WiFi.softAP(WIFI_AP_SSID, WIFI_AP_PASS, 1, 0, SECURITY_AP_MAX_CLIENTS);
    ipStr = WiFi.softAPIP().toString();
    Serial.print(F("\nSTA failed, secure SoftAP started: "));
    Serial.println(ipStr);
  }
#else
  // Secure default: stay off shared routers; use the isolated SoftAP only.
  WiFi.mode(WIFI_AP);
  WiFi.softAP(WIFI_AP_SSID, WIFI_AP_PASS, 1, 0, SECURITY_AP_MAX_CLIENTS);
  ipStr = WiFi.softAPIP().toString();
  Serial.print(F("\nSecure SoftAP: "));
  Serial.println(ipStr);
#endif

  snprintf(csrfToken, sizeof(csrfToken), "%08lx%08lx%08lx%08lx",
           (unsigned long)ESP.random(), (unsigned long)ESP.random(),
           (unsigned long)ESP.random(), (unsigned long)ESP.random());

  // ESP8266WebServer only exposes headers explicitly collected.
  server.collectHeaders("X-CSRF-Token");

  // Seed each simulated ladder with its starting status so the log is not empty
  for (int i = 0; i < 2; i++) {
    peerLastCode[i] = peerStatus(peers[i]);
    peerPushLog(i, peerLastCode[i]);
  }

#if SECURITY_PROXY_PY
  // Authenticated reverse proxy to the old PC Python dashboard.
  // Keeping Python alive preserves every database / fire / simulation feature.
  server.onNotFound([this]() { handleProxyRequest(); });
#else
  server.on("/", HTTP_GET, [this]() { if (!requireAuth()) return; handleDashboard(); });
  server.on("/api/status", HTTP_GET, [this]() { if (!requireAuth()) return; handleApiStatus(); });
  server.on("/api/ack", HTTP_POST, [this]() { if (!requireAuth() || !requireCsrf()) return; handleApiAck(); });
  server.on("/api/tare", HTTP_POST, [this]() { if (!requireAuth() || !requireCsrf()) return; handleApiTare(); });
  server.on("/api/gas", HTTP_POST, [this]() { if (!requireAuth() || !requireCsrf()) return; handleApiGas(); });
  server.on("/api/peer_alert", HTTP_POST, [this]() { if (!requireAuth() || !requireCsrf()) return; handleApiPeerAlert(); });
  server.on("/api/peer", HTTP_GET, [this]() { if (!requireAuth()) return; handleApiPeer(); });
  server.on("/api/peer", HTTP_POST, [this]() { if (!requireAuth() || !requireCsrf()) return; handleApiPeer(); });
  server.on("/api/log", HTTP_GET, [this]() { if (!requireAuth()) return; handleApiLog(); });
  server.on("/api/log/clear", HTTP_POST, [this]() { if (!requireAuth() || !requireCsrf()) return; handleApiLogClear(); });
#endif

  server.begin();
}

// =====================================================================
//  Periodic tasks
// =====================================================================
void LadderWeb::update() {
  server.handleClient();

  // Propagate escalated alarms to the simulated peers (fleet alerting demo)
  const AlarmState &st = alarms.getState();
  bool alertPeers = st.escalated || gas1.hazard;
  peers[0].alertSent = alertPeers;
  peers[1].alertSent = alertPeers;

  // Record a peer event whenever its derived status changes
  for (int i = 0; i < 2; i++) {
    const char *code = peerStatus(peers[i]);
    if (strcmp(code, peerLastCode[i]) != 0) {
      peerLastCode[i] = code;
      peerPushLog(i, code);
    }
  }
}

String LadderWeb::getIpString() const {
  return ipStr;
}

// =====================================================================
//  Handlers
// =====================================================================
bool LadderWeb::requireAuth() {
  if (server.authenticate(SECURITY_WEB_USER, SECURITY_WEB_PASS)) return true;
  server.requestAuthentication(BASIC_AUTH, "SmartLadder Secure");
  return false;
}

bool LadderWeb::requireCsrf() {
  if (server.header("X-CSRF-Token") == csrfToken) return true;
  server.send(403, "application/json", "{\"ok\":false,\"err\":\"bad csrf token\"}");
  return false;
}

#if SECURITY_PROXY_PY
static String proxyUrlEncode(const String &raw) {
  static const char hex[] = "0123456789ABCDEF";
  String out;
  out.reserve(raw.length() * 3);
  for (size_t i = 0; i < raw.length(); i++) {
    uint8_t c = (uint8_t)raw[i];
    if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
        (c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.' || c == '~') {
      out += (char)c;
    } else {
      out += '%';
      out += hex[c >> 4];
      out += hex[c & 0x0F];
    }
  }
  return out;
}

void LadderWeb::handleProxyRequest() {
  if (!requireAuth()) return;
  if (server.method() == HTTP_POST) {
    if (!requireCsrf()) return;
  } else if (server.method() != HTTP_GET) {
    server.send(405, "text/plain", "Method Not Allowed");
    return;
  }
  bool page = server.method() == HTTP_GET &&
              (server.uri() == "/" || server.uri() == "/db");
  proxyToPython(page);
}

bool LadderWeb::proxyToPython(bool setCsrfCookie) {
  // Forward the request, including query arguments, to the PC Python server.
  String target = server.uri();
  bool first = true;
  for (int i = 0; i < server.args(); i++) {
    String name = server.argName(i);
    if (name == "plain") continue;  // old dashboard only uses query args
    target += first ? '?' : '&';
    target += proxyUrlEncode(name);
    target += '=';
    target += proxyUrlEncode(server.arg(i));
    first = false;
  }

  WiFiClient py;
  py.setTimeout(5000);
  if (!py.connect(SECURITY_PY_SERVER_IP, SECURITY_PY_SERVER_PORT)) {
    server.send(502, "text/plain",
                "PC Python dashboard is not reachable. Start ladder_server.py on the PC.");
    return false;
  }

  bool post = server.method() == HTTP_POST;
  py.print(post ? "POST " : "GET ");
  py.print(target);
  py.print(" HTTP/1.0\r\nHost: ");
  py.print(SECURITY_PY_SERVER_IP);
  py.print(':');
  py.print(SECURITY_PY_SERVER_PORT);
  py.print("\r\nConnection: close\r\n");
  if (post) py.print("Content-Length: 0\r\n");
  py.print("\r\n");

  String statusLine = py.readStringUntil('\n');
  statusLine.trim();
  int sp = statusLine.indexOf(' ');
  if (sp < 0) {
    py.stop();
    server.send(502, "text/plain", "Bad response from PC Python dashboard.");
    return false;
  }
  int code = statusLine.substring(sp + 1).toInt();
  String contentType = "text/html";
  long contentLength = -1;
  while (true) {
    String h = py.readStringUntil('\n');
    h.trim();
    if (h.length() == 0) break;
    int colon = h.indexOf(':');
    if (colon <= 0) continue;
    String name = h.substring(0, colon);
    String value = h.substring(colon + 1);
    name.trim();
    value.trim();
    if (name.equalsIgnoreCase("Content-Type")) contentType = value;
    else if (name.equalsIgnoreCase("Content-Length")) contentLength = value.toInt();
  }
  if (contentLength < 0) {
    py.stop();
    server.send(502, "text/plain", "PC Python dashboard sent no Content-Length.");
    return false;
  }

  if (setCsrfCookie) {
    server.sendHeader("Set-Cookie", String("SL_CSRF=") + csrfToken + "; Path=/; SameSite=Strict");
  }
  server.sendHeader("Cache-Control", "no-store");
  server.sendHeader("X-Frame-Options", "DENY");
  server.sendHeader("X-Content-Type-Options", "nosniff");
  if (contentLength > 0) {
    server.send(code, contentType.c_str(), &py, (size_t)contentLength);
  } else {
    server.send(code, contentType.c_str(), String());
  }
  py.stop();
  return true;
}
#endif

void LadderWeb::handleDashboard() {
  server.sendHeader("Set-Cookie", String("SL_CSRF=") + csrfToken + "; Path=/; SameSite=Strict");
  server.sendHeader("Cache-Control", "no-store");
  server.sendHeader("X-Frame-Options", "DENY");
  server.sendHeader("X-Content-Type-Options", "nosniff");
  server.send_P(200, "text/html", DASHBOARD_HTML);
}

void LadderWeb::handleApiAck() {
  alarms.acknowledge();
  sensors.clearFallLatch();
  server.send(200, "application/json", "{\"ok\":true}");
}

void LadderWeb::handleApiTare() {
#if USE_NANO_LINK
  // Gateway build: the load cells hang off the Nano. Taring here would clock
  // pins that are not connected and block the web server for ~1 s. Use the
  // Nano's SW11 long-press (2.5 s) instead.
  server.send(200, "application/json", "{\"ok\":false,\"err\":\"tare on Nano (SW11 2.5s)\"}");
#else
  sensors.tareWeights();
  server.send(200, "application/json", "{\"ok\":true}");
#endif
}

// Legacy endpoint kept for the fire-spread demo (writes ladder 1 + both peers)
void LadderWeb::handleApiGas() {
  if (server.hasArg("s1")) gas1.smokePpm = server.arg("s1").toFloat();
  if (server.hasArg("c1")) gas1.co2Ppm   = server.arg("c1").toFloat();
  if (server.hasArg("s2")) peers[0].smokePpm = server.arg("s2").toFloat();
  if (server.hasArg("c2")) peers[0].co2Ppm   = server.arg("c2").toFloat();
  if (server.hasArg("s3")) peers[1].smokePpm = server.arg("s3").toFloat();
  if (server.hasArg("c3")) peers[1].co2Ppm   = server.arg("c3").toFloat();

  gas1.aqi = gas1.smokePpm * 0.5f + (gas1.co2Ppm - 400.0f) * 0.1f;
  gas1.hazard = (gas1.smokePpm > 200.0f || gas1.co2Ppm > 1200.0f);

  for (int i = 0; i < 2; i++) {
    peers[i].aqi = peers[i].smokePpm * 0.5f + (peers[i].co2Ppm - 400.0f) * 0.1f;
  }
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

// GET  /api/peer?id=LADDER-02         -> values + RAM log
// POST /api/peer?id=..&wl=..&wr=..    -> edit simulated components
void LadderWeb::handleApiPeer() {
  int idx = peerIndexFromArg();
  if (idx < 0) {
    server.send(404, "application/json", "{\"ok\":false,\"err\":\"unknown ladder id\"}");
    return;
  }

  if (server.method() == HTTP_POST) {
    PeerLadder &p = peers[idx];

    if (server.hasArg("reset")) {
      if (idx == 0) {
        p.weightLeftG = 120.0f; p.weightRightG = 118.0f;
        p.tiltDeg = 2.0f; p.heightCm = 180.0f;
        p.smokePpm = 15.0f; p.co2Ppm = 430.0f;
      } else {
        p.weightLeftG = 90.0f; p.weightRightG = 95.0f;
        p.tiltDeg = 1.0f; p.heightCm = 150.0f;
        p.smokePpm = 12.0f; p.co2Ppm = 410.0f;
      }
    } else {
      if (server.hasArg("wl"))   p.weightLeftG  = server.arg("wl").toFloat();
      if (server.hasArg("wr"))   p.weightRightG = server.arg("wr").toFloat();
      if (server.hasArg("tilt")) p.tiltDeg      = server.arg("tilt").toFloat();
      if (server.hasArg("h"))    p.heightCm     = server.arg("h").toFloat();
      if (server.hasArg("s"))    p.smokePpm     = server.arg("s").toFloat();
      if (server.hasArg("c"))    p.co2Ppm       = server.arg("c").toFloat();
    }

    p.aqi = p.smokePpm * 0.5f + (p.co2Ppm - 400.0f) * 0.1f;
    if (p.smokePpm > 200.0f || p.co2Ppm > 1200.0f) {
      incomingPeerAlert = true;
    }
  }

  server.send(200, "application/json", peerJson(idx, true));
}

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

void LadderWeb::handleApiLogClear() {
  bool ok = history.clear();
  server.send(200, "application/json", ok ? "{\"ok\":true}" : "{\"ok\":false}");
}

// =====================================================================
//  Simulated-ladder helpers
// =====================================================================
int LadderWeb::peerIndexFromArg() {
  if (!server.hasArg("id")) return -1;
  String id = server.arg("id");
  for (int i = 0; i < 2; i++) {
    if (id == peers[i].id) return i;
  }
  return -1;
}

// Same thresholds as the real ladder, applied to the simulated values
const char *LadderWeb::peerStatus(const PeerLadder &p) {
  if (p.smokePpm > 200.0f || p.co2Ppm > 1200.0f) return "GAS HAZARD";

  float total = p.weightLeftG + p.weightRightG;
  if (total > WEIGHT_MAX_TOTAL_G) return "OVERLOAD";
  if (fabsf(p.tiltDeg) > TILT_UNBALANCE_DEG) return "TILT UNBALANCE";

  float diff = fabsf(p.weightLeftG - p.weightRightG);
  if (total >= WEIGHT_MIN_ACTIVE_G &&
      diff > WEIGHT_UNBAL_MIN_DIFF_G &&
      (diff / total) > WEIGHT_UNBAL_RATIO) {
    return "WT UNBALANCE";
  }
  return "OK";
}

void LadderWeb::peerPushLog(int idx, const char *code) {
  uint8_t &head  = peerEvHead[idx];
  uint8_t &count = peerEvCount[idx];

  peerEv[idx][head].up = millis();
  strncpy(peerEv[idx][head].code, code, sizeof(peerEv[idx][head].code) - 1);
  peerEv[idx][head].code[sizeof(peerEv[idx][head].code) - 1] = '\0';

  head = (uint8_t)((head + 1) % PEER_LOG_MAX);
  if (count < PEER_LOG_MAX) count++;
}

String LadderWeb::peerJson(int idx, bool withLog) {
  PeerLadder &p = peers[idx];
  float total = p.weightLeftG + p.weightRightG;
  float diff  = fabsf(p.weightLeftG - p.weightRightG);
  float imb   = (total >= WEIGHT_MIN_ACTIVE_G) ? (diff / total) * 100.0f : 0.0f;

  String js = "{";
  js += "\"id\":\"" + String(p.id) + "\",";
  js += "\"lat\":" + String(p.lat, 5) + ",\"lng\":" + String(p.lng, 5) + ",";
  js += "\"weight\":{\"left_g\":" + String(p.weightLeftG, 1) +
        ",\"right_g\":"          + String(p.weightRightG, 1) +
        ",\"total_g\":"          + String(total, 1) +
        ",\"imb_pct\":"          + String(imb, 1) + "},";
  js += "\"tilt_deg\":"  + String(p.tiltDeg, 1) + ",";
  js += "\"height_cm\":" + String(p.heightCm, 1) + ",";
  js += "\"gas\":{\"smoke\":" + String(p.smokePpm, 0) +
        ",\"co2\":"            + String(p.co2Ppm, 0) +
        ",\"aqi\":"            + String(p.aqi, 1) + "},";
  js += "\"status\":\"" + String(peerStatus(p)) + "\",";
  js += "\"alert\":" + String(p.alertSent ? "true" : "false");

  if (withLog) {
    js += ",\"log\":[";
    uint8_t n = peerEvCount[idx];
    uint8_t start = (n == PEER_LOG_MAX) ? peerEvHead[idx] : 0;
    for (uint8_t i = 0; i < n; i++) {
      uint8_t k = (uint8_t)((start + i) % PEER_LOG_MAX);
      if (i) js += ",";
      js += "{\"up\":" + String(peerEv[idx][k].up) +
            ",\"c\":\"" + String(peerEv[idx][k].code) + "\"}";
    }
    js += "]";
  }

  js += "}";
  return js;
}

// =====================================================================
//  Fire spread estimate (smoke-weighted centroid of the fleet)
// =====================================================================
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

// =====================================================================
//  /api/status - fleet snapshot
// =====================================================================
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
  json += "\"left_g\":"  + String(t.weightLeftG, 1) + ",";
  json += "\"right_g\":" + String(t.weightRightG, 1) + ",";
  json += "\"total_g\":" + String(t.weightTotalG, 1) + ",";
  json += "\"imb_pct\":" + String(t.weightImbalancePct, 1) + ",";
  json += "\"unbalance\":" + String(t.weightUnbalance ? "true" : "false") + ",";
  json += "\"overload\":"  + String(t.weightOverload ? "true" : "false") + "},";

  json += "\"height\":{";
  json += "\"tilt_deg\":"   + String(t.tiltDeg, 1) + ",";
  json += "\"tilt_unbal\":" + String(t.heightTiltUnbalance ? "true" : "false") + ",";
  json += "\"cm\":"         + String(t.heightCm, 1) + ",";
  json += "\"valid\":"      + String(t.heightValid ? "true" : "false") + ",";
  json += "\"accel_g\":"    + String(t.accelMagG, 2) + ",";
  json += "\"roll1_deg\":"  + String(t.roll1Deg, 1) + ",";
  json += "\"pitch1_deg\":" + String(t.pitch1Deg, 1) + ",";
  json += "\"roll2_deg\":"  + String(t.roll2Deg, 1) + ",";
  json += "\"pitch2_deg\":" + String(t.pitch2Deg, 1) + ",";
  json += "\"imu1_ok\":"    + String(t.imu1Ok ? "true" : "false") + ",";
  json += "\"imu2_ok\":"    + String(t.imu2Ok ? "true" : "false") + ",";
  json += "\"fall\":"       + String(t.fallDetected ? "true" : "false") + "},";

  json += "\"alarm\":{";
  json += String("\"code\":\"") + alarms.getCodeString() + "\",";
  json += "\"active\":"    + String(st.active ? "true" : "false") + ",";
  json += "\"acked\":"     + String(st.acknowledged ? "true" : "false") + ",";
  json += "\"escalated\":" + String(st.escalated ? "true" : "false") + "},";

  json += "\"fire\":{";
  json += "\"active\":" + String((fLat != 0.0f) ? "true" : "false") + ",";
  json += "\"lat\":"    + String(fLat, 5) + ",\"lng\":" + String(fLng, 5) + ",";
  json += "\"spread\":\"" + spread + "\"},";

  json += "\"link\":{";
#if USE_NANO_LINK
  json += "\"ok\":" + String(sensors.linkAlive() ? "true" : "false") + ",";
  json += "\"seq\":" + String((unsigned)sensors.linkSeq()) + "},";
#else
  json += "\"ok\":true,\"seq\":0},";   // single-board build: link not used
#endif

  json += "\"peers\":[";
  for (int i = 0; i < 2; i++) {
    float total = peers[i].weightLeftG + peers[i].weightRightG;
    json += "{\"id\":\"" + String(peers[i].id) + "\",";
    json += "\"lat\":" + String(peers[i].lat, 5) + ",\"lng\":" + String(peers[i].lng, 5) + ",";
    json += "\"alert\":"   + String(peers[i].alertSent ? "true" : "false") + ",";
    json += "\"status\":\"" + String(peerStatus(peers[i])) + "\",";
    json += "\"total_g\":"   + String(total, 1) + ",";
    json += "\"tilt_deg\":"  + String(peers[i].tiltDeg, 1) + ",";
    json += "\"height_cm\":" + String(peers[i].heightCm, 1) + ",";
    json += "\"smoke\":"     + String(peers[i].smokePpm, 0) + ",";
    json += "\"co2\":"       + String(peers[i].co2Ppm, 0) + "}";
    if (i == 0) json += ",";
  }
  json += "]";

  json += "}";
  server.send(200, "application/json", json);
}

#endif  // BOARD_HAS_NETWORK
