#!/usr/bin/env python3
"""
Smart Ladder - PC bridge server (no WiFi needed).

Reads the Arduino Nano over USB serial, serves the dashboard, and opens
your browser.

    pip install pyserial
    python ladder_server.py            # auto-detects the Arduino COM port
    python ladder_server.py --com COM5 # force a port
    python ladder_server.py --port 9000 --no-browser
    python ladder_server.py --debug    # echo every raw serial line

Serial line it expects (1 Hz, from SmartLadder.ino on the AVR build):
    L:12.3g R:45.6g Tilt:1.8d H:286.4cm |a|:1.01g Alm:OK link:0
"""
import argparse, json, math, os, re, sqlite3, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEBUG = False          # --debug: echo every serial line and whether it parsed
MAXLAD, MINACT, TILT_MAX = 5000.0, 50.0, 8.0
UNBAL_RATIO, UNBAL_DIFF = 0.30, 100.0
PORT = 8766

DASHBOARD_HTML = r"""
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
  canvas{width:100%;height:475px;background:#0a1020;border-radius:8px;border:1px solid #24304a;}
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
    <span style="margin-left:auto;display:flex;gap:8px;align-items:center;">
      <a href="/db" style="color:#7dd3fc;text-decoration:none;font-size:12px;border:1px solid #24304a;padding:3px 8px;border-radius:6px;">DB &rarr;</a>
      <span class="fake">web v3 &middot; 11-Dec-2026</span>
    </span>
  </div>
  <div id="banner" class="banner"></div>
  <div class="grid" id="fleetCards"></div>

  <div class="card" style="margin-top:10px;">
    <b>Fleet Map &amp; Fire Estimate</b>
    <div id="fireInfo" class="fake" style="margin:6px 0;">Fire Est: None | Spread: Normal</div>
    <canvas id="map" width="960" height="475"></canvas>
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
  if (d.alarm.escalated){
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
    ? 'Fire Src: (' + d.fire.lat.toFixed(5) + ', ' + d.fire.lng.toFixed(5) + ')'
      + ' | Spread: ' + d.fire.spread
      + ' | ' + d.fire.ladders + ' ladder(s), ' + (d.fire.smoke||0).toFixed(0) + ' ppm total'
      + ' | conf ' + (d.fire.confidence||0).toFixed(2)
    : 'Fire Est: None | Spread: Normal';
  drawMap(d);
}

function drawMap(d){
  const cv = $('map'), ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, cv.width, cv.height);
  const nodes = [{id:d.id, lat:d.lat, lng:d.lng, color:d.alarm.active ? '#f87171' : '#34d399'}];
  d.peers.forEach(p => nodes.push({id:p.id, lat:p.lat, lng:p.lng, color:p.alert ? '#fbbf24' : '#38bdf8'}));

  /* fit the view to whatever is on screen, with 18% padding, so the taller
     canvas is actually used instead of drawing a small cluster in the middle */
  const pt = nodes.map(n => [n.lat, n.lng]);
  if (d.fire.active) pt.push([d.fire.lat, d.fire.lng]);
  (d.fire.path||[]).forEach(q => pt.push([q.lat, q.lng]));
  let laMin = Math.min.apply(null, pt.map(q => q[0])), laMax = Math.max.apply(null, pt.map(q => q[0]));
  let lnMin = Math.min.apply(null, pt.map(q => q[1])), lnMax = Math.max.apply(null, pt.map(q => q[1]));
  const laPad = Math.max((laMax-laMin)*0.18, 0.00020), lnPad = Math.max((lnMax-lnMin)*0.18, 0.00020);
  laMin -= laPad; laMax += laPad; lnMin -= lnPad; lnMax += lnPad;
  const toXY = (lat,lng) => [((lng-lnMin)/(lnMax-lnMin))*cv.width,
                             cv.height-((lat-laMin)/(laMax-laMin))*cv.height];
  nodes.forEach(n => {
    const xy = toXY(n.lat, n.lng);
    ctx.fillStyle = n.color; ctx.beginPath(); ctx.arc(xy[0], xy[1], 8, 0, 6.28); ctx.fill();
    ctx.fillStyle = '#e2e8f0'; ctx.font = '12px sans-serif'; ctx.fillText(n.id, xy[0]+12, xy[1]+4);
  });
  if (d.fire.active){
    const f = toXY(d.fire.lat, d.fire.lng);

    /* (a) centroid track - older segments fade out */
    const path = d.fire.path || [];
    for (let i = 1; i < path.length; i++){
      const a = toXY(path[i-1].lat, path[i-1].lng);
      const c2 = toXY(path[i].lat, path[i].lng);
      ctx.strokeStyle = 'rgba(248,113,113,' + (0.15 + 0.65 * i / path.length).toFixed(2) + ')';
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(c2[0], c2[1]); ctx.stroke();
    }

    /* (b) one ring PER hazardous ladder, radius grows with ppm */
    (d.fire.sources||[]).forEach(s => {
      const q = toXY(s.lat, s.lng);
      const r = Math.min(34, 14 + s.smoke / 60);
      ctx.save();
      ctx.setLineDash([5,3]); ctx.strokeStyle = 'rgba(248,113,113,0.9)'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, 6.28); ctx.stroke();
      ctx.restore();
      ctx.fillStyle = 'rgba(252,165,165,0.95)'; ctx.font = '11px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(Math.round(s.smoke) + 'ppm', q[0], q[1] + r + 14);
      ctx.textAlign = 'left';
      ctx.save();
      ctx.setLineDash([2,4]); ctx.strokeStyle = 'rgba(239,68,68,0.40)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(q[0], q[1]); ctx.lineTo(f[0], f[1]); ctx.stroke();
      ctx.restore();
    });

    /* (c) arrow for the last movement, so 'SW' is self-evident */
    if (d.fire.prev){
      const a = toXY(d.fire.prev.lat, d.fire.prev.lng);
      const ang = Math.atan2(f[1]-a[1], f[0]-a[0]);
      ctx.strokeStyle = '#fca5a5'; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(f[0], f[1]); ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(f[0], f[1]);
      ctx.lineTo(f[0]-13*Math.cos(ang-0.4), f[1]-13*Math.sin(ang-0.4));
      ctx.lineTo(f[0]-13*Math.cos(ang+0.4), f[1]-13*Math.sin(ang+0.4));
      ctx.closePath(); ctx.fillStyle = '#fca5a5'; ctx.fill();
    }

    /* (d) estimated source = smoke-weighted centroid */
    ctx.save();
    ctx.setLineDash([6,4]); ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(f[0], f[1], 18, 0, 6.28); ctx.stroke();
    ctx.restore();
    ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(f[0]-26, f[1]); ctx.lineTo(f[0]+26, f[1]);
    ctx.moveTo(f[0], f[1]-26); ctx.lineTo(f[0], f[1]+26);
    ctx.stroke();
    ctx.fillStyle = '#fca5a5'; ctx.font = '11px sans-serif';
    ctx.fillText('SRC x' + d.fire.ladders + ' - ' + d.fire.spread, f[0]-34, f[1]-46);
    ctx.fillStyle = 'rgba(148,163,184,0.9)'; ctx.font = '10px sans-serif';
    ctx.fillText(path.length + ' track pts', f[0]-34, f[1]-34);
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
    '<div class="card"><b>Motion (LIS3DSH)</b>' +
      '<div class="row"><span class="k">Tilt</span><span>' + t.tilt_deg.toFixed(1) + ' &deg;' + (t.tilt_unbal ? ' !' : '') + '</span></div>' +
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
"""

# ----------------------------------------------------------------- state
SERIAL_OK = False
LINK_ERR = 0
LAST_RX = 0.0
REAL = dict(wl=0.0, wr=0.0, tilt=0.0, h=-1.0, accel=0.0, code="OK",
            fall=False, tilt_unbal=False, w_unbal=False, overload=False,
            h_valid=False)
REAL_LOG = []          # [{"ts":epoch,"up":ms,"c":code,"w":..,"tilt":..,"h":..,"fall":..}]
PEERS = {
    "LADDER-02": dict(id="LADDER-02", lat=22.4201, lng=114.2076, wl=120.0, wr=118.0,
                      tilt=2.0, h=180.0, s=15.0, c=430.0, alert=False,
                      log=[{"up": 1200, "c": "OK"}]),
    "LADDER-03": dict(id="LADDER-03", lat=22.4191, lng=114.2082, wl=90.0, wr=95.0,
                      tilt=1.0, h=150.0, s=12.0, c=410.0, alert=False,
                      log=[{"up": 1300, "c": "OK"}]),
}
GAS1 = dict(smoke=10.0, co2=420.0)
LINE_RE = re.compile(
    r"L:(-?\d+(?:\.\d+)?)g R:(-?\d+(?:\.\d+)?)g Tilt:(-?\d+(?:\.\d+)?)d "
    r"H:(--|-?\d+(?:\.\d+)?)cm \|a\|:(\d+(?:\.\d+)?)g Alm:(\S[^|]*?) link:(\d+)")


def peer_status(p):
    if p["s"] > 200 or p["c"] > 1200: return "GAS HAZARD"
    total = p["wl"] + p["wr"]
    if total > MAXLAD: return "OVERLOAD"
    if abs(p["tilt"]) > TILT_MAX: return "TILT UNBALANCE"
    diff = abs(p["wl"] - p["wr"])
    if total >= MINACT and diff > UNBAL_DIFF and diff / total > UNBAL_RATIO:
        return "WT UNBALANCE"
    return "OK"


PREV_FIRE = {"lat": None, "lng": None, "dir": None}
FIRE_PATH = []          # [{"ts":..,"lat":..,"lng":..}] - centroid track
FIRE_PATH_MAX = 40      # ~1 minute of movement at a 1.5 s poll


def fire_estimate():
    """Weighted centroid of every ladder that reports gas above threshold.

    Same maths as the firmware: hazard if smoke > 200 ppm or CO2 > 1200 ppm,
    centroid weighted by smoke, spread = bearing to the previous centroid.
    """
    pts = [dict(id="LADDER-01", lat=22.4196, lng=114.2068,
                s=GAS1["smoke"], c=GAS1["co2"])]
    for q in PEERS.values():
        pts.append(dict(id=q["id"], lat=q["lat"], lng=q["lng"], s=q["s"], c=q["c"]))

    haz = [q for q in pts if q["s"] > 200 or q["c"] > 1200]
    if not haz:
        PREV_FIRE.update(lat=None, lng=None, dir=None)
        FIRE_PATH.clear()
        return {"active": False, "lat": 0.0, "lng": 0.0, "spread": "None",
                "ladders": 0, "confidence": 0.0, "smoke": 0.0, "sources": []}

    sw = sum(q["s"] for q in haz)
    if sw > 0:
        lat = sum(q["s"] * q["lat"] for q in haz) / sw
        lng = sum(q["s"] * q["lng"] for q in haz) / sw
    else:
        lat = sum(q["lat"] for q in haz) / len(haz)
        lng = sum(q["lng"] for q in haz) / len(haz)

    # The reference point only advances when the centroid really moves, so the
    # last known direction stays on screen instead of flipping to STEADY on the
    # very next poll (the dashboard polls every 1.5 s).
    prev = None
    if PREV_FIRE["lat"] is None:
        spread = "NEW"
        PREV_FIRE.update(lat=lat, lng=lng, dir=spread)
        FIRE_PATH.append({"ts": int(time.time()), "lat": lat, "lng": lng})
    else:
        dn = (lat - PREV_FIRE["lat"]) * 111320.0
        de = (lng - PREV_FIRE["lng"]) * 111320.0 * math.cos(math.radians(lat))
        if math.hypot(dn, de) < 0.5:
            spread = PREV_FIRE["dir"] or "STEADY"
        else:
            brg = (math.degrees(math.atan2(de, dn)) + 360.0) % 360.0
            spread = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((brg + 22.5) // 45) % 8]
            prev = {"lat": PREV_FIRE["lat"], "lng": PREV_FIRE["lng"]}
            PREV_FIRE.update(lat=lat, lng=lng, dir=spread)
            FIRE_PATH.append({"ts": int(time.time()), "lat": lat, "lng": lng})
            del FIRE_PATH[:-FIRE_PATH_MAX]

    conf = round(min(1.0, len(haz) / 2.0) * min(1.0, sw / 400.0), 2)
    return {"active": True, "lat": lat, "lng": lng, "spread": spread,
            "ladders": len(haz), "confidence": conf, "smoke": round(sw, 1),
            "sources": [{"id": q["id"], "lat": q["lat"], "lng": q["lng"],
                         "smoke": q["s"], "co2": q["c"]} for q in haz],
            "path": list(FIRE_PATH), "prev": prev}


def apply_line(line):
    """Parse one telemetry line and update REAL (+ event log on change)."""
    global REAL, LAST_RX
    m = LINE_RE.search(line)
    if not m:
        return False
    wl, wr = float(m.group(1)), float(m.group(2))
    tilt = float(m.group(3))
    hvalid = m.group(4) != "--"
    h = float(m.group(4)) if hvalid else -1.0
    accel, code = float(m.group(5)), m.group(6).strip()
    total = wl + wr
    diff = abs(wl - wr)
    imb = (diff / total * 100.0) if total >= MINACT else 0.0
    old = REAL["code"]
    REAL.update(wl=wl, wr=wr, tilt=tilt, h=h, accel=accel, code=code,
                h_valid=hvalid, fall=(code == "FALL DETECTED"),
                tilt_unbal=(code == "TILT UNBALANCE"),
                w_unbal=(code == "WT UNBALANCE"),
                overload=(code == "OVERLOAD"))
    if code != old:
        REAL_LOG.append(dict(ts=int(time.time()), up=0, c=code,
                             w=int(total), tilt=int(round(tilt)),
                             h=int(h) if hvalid else -1,
                             fall=1 if REAL["fall"] else 0, esc=0, ack=0))
        del REAL_LOG[:-40]
    LAST_RX = time.time()
    return True


def serial_worker(port, baud):
    global SERIAL_OK, LINK_ERR
    try:
        import serial
    except ImportError:
        print("  [!] pyserial missing ->  pip install pyserial")
        return
    while True:
        try:
            with serial.Serial(port, baud, timeout=2) as ser:
                SERIAL_OK = True
                print("  serial   : %s @ %d baud (connected)" % (port, baud), flush=True)
                while True:
                    raw = ser.readline().decode("utf-8", "ignore").strip()
                    if not raw:
                        continue
                    if apply_line(raw):
                        LINK_ERR = 0
                        if DEBUG:
                            print("  rx  OK   " + raw, flush=True)
                    elif raw.startswith("==="):
                        print("  board    : " + raw, flush=True)
                    elif DEBUG:
                        print("  rx  ???  " + repr(raw), flush=True)
        except Exception as exc:
            SERIAL_OK = False
            print("  serial   : %s (retrying in 3 s)" % exc, flush=True)
            time.sleep(3)


def autodetect():
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    hits = []
    for p in list_ports.comports():
        blob = " ".join(str(x) for x in (p.device, p.description, p.hwid)).lower()
        score = 0
        if "arduino" in blob: score += 3
        if "ch340" in blob or "ch341" in blob: score += 3
        if "usb" in blob: score += 1
        hits.append((score, p.device, p.description))
    hits.sort(reverse=True)
    for score, dev, desc in hits:
        if score >= 3:
            print("  found    : %s (%s)" % (dev, desc), flush=True)
            return dev
    return None



# =====================================================================
#  SQLite persistence + /db explorer
#  The DB is the source of truth for history; RAM stays the live cache.
# =====================================================================
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ladder.db")
DB_READONLY = dict(uri=True)

DB_SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS ladders (
  id TEXT PRIMARY KEY, name TEXT, lat REAL, lng REAL,
  rated_load_g INTEGER DEFAULT 150000, rated_du INTEGER DEFAULT 10000,
  commissioned_ts INTEGER, active INTEGER DEFAULT 1, notes TEXT);
CREATE TABLE IF NOT EXISTS alarm_codes (
  code TEXT PRIMARY KEY, severity INTEGER, du_weight INTEGER, description TEXT);
INSERT OR IGNORE INTO alarm_codes VALUES
  ('OK',0,0,'normal / heartbeat'),
  ('WT UNBALANCE',1,5,'left-right load imbalance'),
  ('TILT UNBALANCE',1,5,'tilt over threshold'),
  ('OVERLOAD',2,50,'load above rated capacity'),
  ('PEER ALERT',1,0,'neighbouring ladder escalated'),
  ('GAS HAZARD',3,0,'smoke / CO2 over threshold'),
  ('FALL DETECTED',3,500,'impact after free fall'),
  ('UNKNOWN',1,0,'unmapped alarm state');
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ladder_id TEXT, ts INTEGER, uptime_s INTEGER, code TEXT,
  weight_l_g REAL, weight_r_g REAL, weight_g REAL, imbalance_pct REAL,
  tilt_deg REAL, accel_g REAL, height_cm REAL,
  fall INTEGER DEFAULT 0, overload INTEGER DEFAULT 0, unbal INTEGER DEFAULT 0,
  tilt_unbal INTEGER DEFAULT 0, escalated INTEGER DEFAULT 0, acked INTEGER DEFAULT 0,
  ack_ts INTEGER, link_up INTEGER DEFAULT 1, seq INTEGER, raw TEXT,
  UNIQUE (ladder_id, ts, code));
CREATE TABLE IF NOT EXISTS samples (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ladder_id TEXT, ts INTEGER, weight_g REAL, tilt_deg REAL,
  height_cm REAL, accel_g REAL, UNIQUE (ladder_id, ts));
CREATE TABLE IF NOT EXISTS life (
  ladder_id TEXT PRIMARY KEY, first_ts INTEGER, last_ts INTEGER,
  service_min INTEGER DEFAULT 0, falls INTEGER DEFAULT 0, overloads INTEGER DEFAULT 0,
  unbal INTEGER DEFAULT 0, tilt_events INTEGER DEFAULT 0, escalations INTEGER DEFAULT 0,
  acks INTEGER DEFAULT 0, max_load_g REAL DEFAULT 0, damage_du REAL DEFAULT 0,
  last_maintenance_ts INTEGER, updated_ts INTEGER);
CREATE TABLE IF NOT EXISTS daily (
  date TEXT, ladder_id TEXT, service_min INTEGER DEFAULT 0,
  events INTEGER DEFAULT 0, falls INTEGER DEFAULT 0,
  du_added REAL DEFAULT 0, max_load_g REAL DEFAULT 0, PRIMARY KEY (date, ladder_id));
CREATE TABLE IF NOT EXISTS maintenance (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ladder_id TEXT, ts INTEGER,
  kind TEXT, note TEXT, du_at_event REAL);
CREATE TABLE IF NOT EXISTS gas (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ladder_id TEXT, ts INTEGER,
  smoke_ppm REAL, co2_ppm REAL, aqi REAL, hazard INTEGER DEFAULT 0,
  UNIQUE (ladder_id, ts));
CREATE TABLE IF NOT EXISTS fire_episodes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_ts INTEGER, ended_ts INTEGER,
  centroid_lat REAL, centroid_lng REAL, peak_smoke_ppm REAL,
  ladders_involved INTEGER DEFAULT 0, spread_dir TEXT, spread_deg REAL,
  confidence REAL, status TEXT DEFAULT 'active');
CREATE TABLE IF NOT EXISTS fire_track (
  id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id INTEGER, ts INTEGER,
  lat REAL, lng REAL, spread_dir TEXT, smoke_ppm REAL,
  UNIQUE (episode_id, ts));
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_gas_ts ON gas(ts);
CREATE VIEW IF NOT EXISTS v_ladder_health AS
SELECT l.id AS ladder_id, l.name, l.rated_du, lf.first_ts, lf.last_ts,
       lf.service_min, lf.falls, lf.overloads, lf.unbal, lf.tilt_events,
       lf.max_load_g, lf.damage_du,
       ROUND(100.0 * lf.damage_du / l.rated_du, 1) AS used_pct,
       ROUND(l.rated_du - lf.damage_du, 1) AS du_left,
       CASE WHEN lf.damage_du IS NULL THEN 'NO DATA'
            WHEN lf.damage_du / l.rated_du >= 0.90 THEN 'RETIRE'
            WHEN lf.damage_du / l.rated_du >= 0.75 THEN 'PLAN REPLACEMENT'
            WHEN lf.damage_du / l.rated_du >= 0.50 THEN 'INSPECT QUARTERLY'
            ELSE 'NORMAL' END AS recommendation
FROM ladders l LEFT JOIN life lf ON lf.ladder_id = l.id;
CREATE VIEW IF NOT EXISTS v_ladder_gas_latest AS
SELECT g.* FROM gas g JOIN (SELECT ladder_id, MAX(ts) ts FROM gas GROUP BY ladder_id) m
  ON m.ladder_id = g.ladder_id AND m.ts = g.ts;
"""

DB_SEEDED = {"done": False}
DB_LAST = {"gas": 0.0, "sample": 0.0, "event_idx": 0, "episode": None}
OPEN_EPISODE = {"id": None, "lat": None, "lng": None}


def db_connect(readonly=False):
    if readonly:
        return sqlite3.connect("file:%s?mode=ro" % DB_PATH.replace("\\", "/"), **DB_READONLY)
    con = sqlite3.connect(DB_PATH, timeout=5.0)
    con.row_factory = sqlite3.Row
    return con


def db_init():
    if DB_SEEDED["done"]:
        return
    con = db_connect()
    con.executescript(DB_SCHEMA)
    for lid, (lat, lng) in (("LADDER-01", (22.4196, 114.2068)),
                            ("LADDER-02", (22.4201, 114.2076)),
                            ("LADDER-03", (22.4191, 114.2082))):
        con.execute("INSERT OR IGNORE INTO ladders (id,name,lat,lng) VALUES (?,?,?,?)",
                    (lid, lid, lat, lng))
    con.commit(); con.close()
    DB_SEEDED["done"] = True


def db_persist(d):
    """Write the live picture to SQLite. Throttled so the file does not grow
    faster than it needs to: gas 5 s, samples 30 s, + one row per event."""
    db_init()          # idempotent: makes the module safe to import in tests
    now = time.time()
    con = db_connect()
    try:
        if now - DB_LAST["gas"] >= 5.0:
            DB_LAST["gas"] = now
            rows = [(d["id"], int(now), d["gas"]["smoke"], d["gas"]["co2"],
                     d["gas"]["smoke"] * 0.5 + (d["gas"]["co2"] - 400) * 0.1,
                     1 if d["gas"]["hazard"] else 0)]
            for q in d["peers"]:
                rows.append((q["id"], int(now), q["smoke"], q["co2"],
                             q["smoke"] * 0.5 + (q["co2"] - 400) * 0.1,
                             1 if (q["smoke"] > 200 or q["co2"] > 1200) else 0))
            con.executemany("INSERT OR IGNORE INTO gas (ladder_id,ts,smoke_ppm,co2_ppm,aqi,hazard)"
                            " VALUES (?,?,?,?,?,?)", rows)

        if now - DB_LAST["sample"] >= 30.0:
            DB_LAST["sample"] = now
            w = d["weight"]
            h = d["height"]
            con.execute("INSERT OR IGNORE INTO samples (ladder_id,ts,weight_g,tilt_deg,height_cm,accel_g)"
                        " VALUES (?,?,?,?,?,?)",
                        (d["id"], int(now), w["total_g"], h["tilt_deg"],
                         h["cm"] if h["valid"] else None, h["accel_g"]))

        if len(REAL_LOG) > DB_LAST["event_idx"]:
            for ev in REAL_LOG[DB_LAST["event_idx"]:]:
                con.execute("INSERT OR IGNORE INTO events (ladder_id,ts,code,weight_g,"
                            "tilt_deg,height_cm,fall,acked,raw) VALUES (?,?,?,?,?,?,?,?,?)",
                            ("LADDER-01", ev.get("ts", int(now)), ev["c"], ev.get("w"),
                             ev.get("tilt"), ev.get("h"), ev.get("fall", 0),
                             ev.get("ack", 0), json.dumps(ev)))
            DB_LAST["event_idx"] = len(REAL_LOG)

        f = d["fire"]
        if f["active"]:
            if OPEN_EPISODE["id"] is None:
                cur = con.execute("INSERT INTO fire_episodes (started_ts,centroid_lat,"
                                  "centroid_lng,peak_smoke_ppm,ladders_involved,spread_dir,"
                                  "spread_deg,confidence,status) VALUES (?,?,?,?,?,?,?,?, 'active')",
                                  (int(now), f["lat"], f["lng"], f["smoke"], f["ladders"],
                                   f["spread"], 0.0, f["confidence"]))
                OPEN_EPISODE["id"] = cur.lastrowid
                OPEN_EPISODE["lat"], OPEN_EPISODE["lng"] = f["lat"], f["lng"]
                con.execute("INSERT OR IGNORE INTO fire_track (episode_id,ts,lat,lng,spread_dir,smoke_ppm)"
                            " VALUES (?,?,?,?,?,?)",
                            (OPEN_EPISODE["id"], int(now), f["lat"], f["lng"], f["spread"], f["smoke"]))
            else:
                con.execute("UPDATE fire_episodes SET centroid_lat=?, centroid_lng=?,"
                            " peak_smoke_ppm=MAX(peak_smoke_ppm,?), ladders_involved=?,"
                            " spread_dir=?, confidence=? WHERE id=?",
                            (f["lat"], f["lng"], f["smoke"], f["ladders"], f["spread"],
                             f["confidence"], OPEN_EPISODE["id"]))
                if OPEN_EPISODE["lat"] is not None and f["prev"]:
                    con.execute("INSERT OR IGNORE INTO fire_track (episode_id,ts,lat,lng,spread_dir,smoke_ppm)"
                                " VALUES (?,?,?,?,?,?)",
                                (OPEN_EPISODE["id"], int(now), f["lat"], f["lng"], f["spread"], f["smoke"]))
                OPEN_EPISODE["lat"], OPEN_EPISODE["lng"] = f["lat"], f["lng"]
        elif OPEN_EPISODE["id"] is not None:
            con.execute("UPDATE fire_episodes SET status='cleared', ended_ts=? WHERE id=?",
                        (int(now), OPEN_EPISODE["id"]))
            OPEN_EPISODE["id"] = None
        con.commit()
    except sqlite3.Error as exc:
        print("  [db] %s" % exc, flush=True)
    finally:
        con.close()


def db_tables():
    con = db_connect(readonly=True)
    try:
        out = []
        for name, kind in con.execute("SELECT name,type FROM sqlite_master WHERE type IN "
                                      "('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type,name"):
            n = con.execute("SELECT COUNT(*) FROM %s" % name).fetchone()[0]
            out.append({"name": name, "kind": kind, "rows": n})
        return out
    finally:
        con.close()


def db_rows(name, limit=100, offset=0): 
    con = db_connect(readonly=True)
    try:
        ok = con.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type IN ('table','view')",
                         (name,)).fetchone()
        if not ok:
            return None
        cur = con.execute("SELECT * FROM %s LIMIT ? OFFSET ?" % name, (limit, offset))
        cols = [c[0] for c in cur.description]
        return {"columns": cols, "rows": [list(r) for r in cur.fetchall()]}
    finally:
        con.close()


def db_query(q, limit=500):
    s = q.strip().rstrip(";").strip()
    low = s.lower()
    if not (low.startswith("select") or low.startswith("with")):
        return {"error": "only SELECT / WITH queries are allowed"}
    if ";" in s:
        return {"error": "one statement only"}
    con = db_connect(readonly=True)
    try:
        cur = con.execute(s)
        cols = [c[0] for c in cur.description] if cur.description else []
        return {"columns": cols, "rows": [list(r) for r in cur.fetchmany(limit)]}
    except sqlite3.Error as exc:
        return {"error": str(exc)}
    finally:
        con.close()



DB_HTML = r"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Ladder - Database</title>
<style>
 *{box-sizing:border-box}
 body{margin:0;background:#0f172a;color:#e2e8f0;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
 header{display:flex;align-items:center;gap:12px;padding:12px 18px;background:#111c34;border-bottom:1px solid #24304a}
 header h1{font-size:16px;margin:0;font-weight:600}
 header a{color:#7dd3fc;text-decoration:none;font-size:13px;border:1px solid #24304a;padding:4px 10px;border-radius:6px}
 header a:hover{background:#1e293b}
 .ver{margin-left:auto;font-size:12px;color:#7c8aa5}
 .wrap{display:flex;gap:14px;padding:14px 18px;align-items:flex-start}
 .side{width:210px;flex:0 0 210px}
 .card{background:#1e293b;border:1px solid #24304a;border-radius:10px;padding:12px}
 .card b{display:block;margin-bottom:8px;font-size:13px;color:#94a3b8;font-weight:600;letter-spacing:.04em;text-transform:uppercase}
 .tbl{display:flex;justify-content:space-between;padding:6px 8px;border-radius:6px;cursor:pointer;font-size:13px}
 .tbl:hover{background:#0f172a}
 .tbl.on{background:#1d4ed8;color:#fff}
 .tbl span.n{color:#94a3b8;font-size:11px}
 .tbl.on span.n{color:#dbeafe}
 .main{flex:1;min-width:0}
 .bar{display:flex;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap}
 .bar h2{font-size:15px;margin:0;font-weight:600}
 .bar .meta{font-size:12px;color:#7c8aa5}
 input,select,textarea,button{font:inherit;color:#e2e8f0;background:#0f172a;
   border:1px solid #24304a;border-radius:6px;padding:5px 8px}
 button{cursor:pointer}
 button:hover{background:#1e293b}
 button.go{background:#1d4ed8;border-color:#1d4ed8;color:#fff}
 button.go:hover{background:#2563eb}
 textarea{width:100%;height:74px;font-family:ui-monospace,Consolas,monospace;font-size:12.5px;resize:vertical}
 .grid{overflow:auto;max-height:46vh;border:1px solid #24304a;border-radius:8px;background:#0b1220}
 table{border-collapse:collapse;width:100%;font-size:12.5px}
 th,td{padding:5px 9px;text-align:left;white-space:nowrap;border-bottom:1px solid #1c2740}
 th{position:sticky;top:0;background:#16233d;color:#93c5fd;font-weight:600;z-index:1}
 td.n{text-align:right;color:#cbd5e1}
 tr:hover td{background:#131f36}
 .err{color:#fca5a5;font-size:13px;margin-top:6px;white-space:pre-wrap}
 .ok{color:#86efac;font-size:12px;margin-top:6px}
 .muted{color:#7c8aa5;font-size:12px}
</style></head><body>
<header>
  <a href="/">&larr; Fleet</a>
  <h1>Database Explorer</h1>
  <span class="ver">SQLite &middot; ladder.db</span>
</header>
<div class="wrap">
  <div class="side">
    <div class="card">
      <b>Tables</b>
      <div id="tables"></div>
      <div class="muted" id="dbinfo" style="margin-top:8px;"></div>
    </div>
  </div>
  <div class="main">
    <div class="card" style="margin-bottom:12px;">
      <div class="bar">
        <h2 id="tname">-</h2>
        <span class="meta" id="tmeta"></span>
        <span style="margin-left:auto;"></span>
        <select id="limit" onchange="reload()">
          <option>25</option><option selected>50</option><option>100</option><option>200</option>
        </select>
        <button onclick="reload()">Refresh</button>
      </div>
      <div class="grid"><table id="tgrid"><tbody><tr><td class="muted">pick a table</td></tr></tbody></table></div>
    </div>

    <div class="card">
      <b>SQL (read-only, SELECT / WITH only)</b>
      <textarea id="sql">SELECT * FROM v_ladder_gas_latest ORDER BY ts DESC LIMIT 20;</textarea>
      <div class="bar" style="margin-top:8px;">
        <button class="go" onclick="runQuery()">Run</button>
        <select id="preset" onchange="applyPreset()">
          <option value="">-- preset query --</option>
          <option value="SELECT * FROM events ORDER BY ts DESC LIMIT 20;">latest 20 events</option>
          <option value="SELECT * FROM fire_episodes ORDER BY started_ts DESC;">fire episodes</option>
          <option value="SELECT * FROM fire_track ORDER BY ts;">fire centroid track</option>
          <option value="SELECT * FROM v_ladder_gas_latest;">latest gas per ladder</option>
          <option value="SELECT * FROM v_ladder_health;">ladder health</option>
          <option value="SELECT code, COUNT(*) AS n FROM events GROUP BY code ORDER BY n DESC;">alarm counts</option>
          <option value="SELECT date(datetime(started_ts,'unixepoch')) d, COUNT(*) n, MAX(peak_smoke_ppm) worst FROM fire_episodes GROUP BY d;">fires per day</option>
        </select>
        <span class="muted">max 500 rows</span>
      </div>
      <div class="err" id="qerr"></div>
      <div class="ok" id="qok"></div>
      <div class="grid" style="margin-top:8px;"><table id="qgrid"><tbody></tbody></table></div>
    </div>
  </div>
</div>
<script>
const $ = i => document.getElementById(i);
let cur = null;

function esc(v){
  if (v === null) return '<span class="muted">NULL</span>';
  return String(v).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
}
function render(tbl, cols, rows){
  if (!cols.length){ tbl.innerHTML = '<tbody><tr><td class="muted">no columns</td></tr></tbody>'; return; }
  let h = '<thead><tr>' + cols.map(c => '<th>' + esc(c) + '</th>').join('') + '</tr></thead><tbody>';
  if (!rows.length) h += '<tr><td class="muted" colspan="' + cols.length + '">0 rows</td></tr>';
  rows.forEach(r => {
    h += '<tr>' + r.map(v => '<td' + (typeof v === 'number' ? ' class="n"' : '') + '>' + esc(v) + '</td>').join('') + '</tr>';
  });
  tbl.innerHTML = h + '</tbody>';
}
async function loadTables(){
  const r = await fetch('/api/db/tables'); const d = await r.json();
  $('tables').innerHTML = d.tables.map(t =>
    '<div class="tbl' + (t.name === cur ? ' on' : '') + '" onclick="loadTable(\'' + t.name + '\')">' +
    '<span>' + t.name + '</span><span class="n">' + t.rows + '</span></div>').join('');
  const tot = d.tables.reduce((a, t) => a + t.rows, 0);
  $('dbinfo').textContent = d.tables.length + ' objects, ' + tot + ' rows total';
}
async function loadTable(name){
  cur = name;
  const lim = $('limit').value;
  const r = await fetch('/api/db/table?name=' + encodeURIComponent(name) + '&limit=' + lim);
  const d = await r.json();
  $('tname').textContent = name;
  $('tmeta').textContent = d.rows ? (d.rows.length + ' rows shown') : '';
  if (d.error){ $('tgrid').innerHTML = '<tbody><tr><td class="err">' + esc(d.error) + '</td></tr></tbody>'; }
  else render($('tgrid'), d.columns, d.rows);
  loadTables();
}
function reload(){ if (cur) loadTable(cur); else loadTables(); }
function applyPreset(){
  const v = $('preset').value; if (!v) return;
  $('sql').value = v; runQuery();
}
async function runQuery(){
  $('qerr').textContent = ''; $('qok').textContent = '';
  const q = $('sql').value.trim(); if (!q) return;
  const r = await fetch('/api/db/query?q=' + encodeURIComponent(q));
  const d = await r.json();
  if (d.error){ $('qerr').textContent = d.error; $('qgrid').innerHTML = ''; return; }
  render($('qgrid'), d.columns, d.rows);
  $('qok').textContent = d.rows.length + ' row(s)';
}
loadTables().then(() => loadTable('v_ladder_gas_latest'));
</script>
</body></html>"""

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, ctype, body):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u, _, q = self.path.partition("?")
        args = dict(kv.split("=", 1) for kv in q.split("&") if "=" in kv)
        if u == "/api/status":
            total = REAL["wl"] + REAL["wr"]
            diff = abs(REAL["wl"] - REAL["wr"])
            imb = (diff / total * 100.0) if total >= MINACT else 0.0
            peers = [dict(id=p["id"], lat=p["lat"], lng=p["lng"], alert=p["alert"],
                          status=peer_status(p), total_g=p["wl"] + p["wr"],
                          tilt_deg=p["tilt"], height_cm=p["h"], smoke=p["s"], co2=p["c"])
                     for p in PEERS.values()]
            alive = (time.time() - LAST_RX) < 5 if LAST_RX else False
            payload = {
                "id": "LADDER-01", "lat": 22.4196, "lng": 114.2068,
                "weight": {"left_g": REAL["wl"], "right_g": REAL["wr"], "total_g": total,
                           "imb_pct": imb, "unbalance": REAL["w_unbal"],
                           "overload": REAL["overload"]},
                "height": {"tilt_deg": REAL["tilt"], "tilt_unbal": REAL["tilt_unbal"],
                           "cm": REAL["h"], "valid": REAL["h_valid"],
                           "accel_g": REAL["accel"], "fall": REAL["fall"]},
                "alarm": {"code": REAL["code"] if alive else "NO SERIAL",
                          "active": REAL["code"] != "OK", "acked": False, "escalated": False},
                "gas": {"smoke": GAS1["smoke"], "co2": GAS1["co2"],
                        "hazard": GAS1["smoke"] > 200 or GAS1["co2"] > 1200},
                "fire": fire_estimate(),
                "peers": peers}
            db_persist(payload)
            self._send(200, "application/json", json.dumps(payload))
        elif u == "/db":
            self._send(200, "text/html; charset=utf-8", DB_HTML)
        elif u == "/api/db/tables":
            self._send(200, "application/json", json.dumps({"tables": db_tables()}))
        elif u == "/api/db/table":
            name = args.get("name", "")
            try:
                limit = max(1, min(500, int(args.get("limit", 100))))
                offset = max(0, int(args.get("offset", 0)))
            except ValueError:
                limit, offset = 100, 0
            data = db_rows(name, limit, offset)
            if data is None:
                self._send(404, "application/json", '{"error":"no such table"}')
            else:
                data.update(name=name, limit=limit, offset=offset)
                self._send(200, "application/json", json.dumps(data))
        elif u == "/api/db/query":
            import urllib.parse as _up
            q = _up.unquote(args.get("q", ""))
            self._send(200, "application/json", json.dumps(db_query(q)))
        elif u == "/api/log":
            n = int(args.get("n", 30))
            self._send(200, "application/json",
                       json.dumps({"count": len(REAL_LOG), "events": REAL_LOG[-n:]}))
        elif u == "/api/peer":
            p = PEERS.get(args.get("id", ""))
            if not p:
                self._send(404, "application/json", '{"ok":false}')
            else:
                self._send(200, "application/json", json.dumps(peer_full(p)))
        else:
            self._send(200, "text/html; charset=utf-8", DASHBOARD_HTML)

    def do_POST(self):
        u, _, q = self.path.partition("?")
        args = {k: v[0] for k, v in
                __import__("urllib.parse", fromlist=["parse_qs"]).parse_qs(q).items()}
        if u == "/api/peer":
            p = PEERS.get(args.get("id"))
            if p:
                old = peer_status(p)
                if "reset" in args:
                    p.update(wl=120.0, wr=118.0, tilt=2.0, h=180.0, s=15.0, c=430.0) \
                        if p["id"] == "LADDER-02" else \
                        p.update(wl=90.0, wr=95.0, tilt=1.0, h=150.0, s=12.0, c=410.0)
                else:
                    for k in ("wl", "wr", "tilt", "h", "s", "c"):
                        if k in args:
                            p[k] = float(args[k])
                new = peer_status(p)
                if new != old:
                    p["log"].append({"up": int(time.time() * 1000) % 900000, "c": new})
                    del p["log"][:-16]
                    if p["s"] > 200 or p["c"] > 1200:
                        for x in PEERS.values():
                            x["alert"] = True
                self._send(200, "application/json", json.dumps(peer_full(p)))
            else:
                self._send(404, "application/json", '{"ok":false}')
        elif u == "/api/gas":
            if "s1" in args: GAS1["smoke"] = float(args["s1"])
            if "c1" in args: GAS1["co2"] = float(args["c1"])
            for idx, pid in (("2", "LADDER-02"), ("3", "LADDER-03")):
                q = PEERS.get(pid)
                if not q:
                    continue
                if "s" + idx in args: q["s"] = float(args["s" + idx])
                if "c" + idx in args: q["c"] = float(args["c" + idx])
            if any(q["s"] > 200 or q["c"] > 1200 for q in PEERS.values()) \
               or GAS1["smoke"] > 200 or GAS1["co2"] > 1200:
                for q in PEERS.values():
                    q["alert"] = True
            else:
                for q in PEERS.values():
                    q["alert"] = False
            self._send(200, "application/json", '{"ok":true}')
        elif u == "/api/log/clear":
            REAL_LOG.clear()
            self._send(200, "application/json", '{"ok":true}')
        else:
            self._send(200, "application/json", '{"ok":true}')

    def log_message(self, *a):
        pass


def peer_full(p):
    total = p["wl"] + p["wr"]
    diff = abs(p["wl"] - p["wr"])
    imb = (diff / total * 100.0) if total >= MINACT else 0.0
    return {"id": p["id"], "lat": p["lat"], "lng": p["lng"],
            "weight": {"left_g": p["wl"], "right_g": p["wr"], "total_g": total, "imb_pct": imb},
            "tilt_deg": p["tilt"], "height_cm": p["h"],
            "gas": {"smoke": p["s"], "co2": p["c"],
                    "aqi": p["s"] * 0.5 + (p["c"] - 400) * 0.1},
            "status": peer_status(p), "alert": p["alert"], "log": p["log"][-16:]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--com", help="serial port, e.g. COM5 (default: auto)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-serial", action="store_true")
    ap.add_argument("--debug", action="store_true",
                    help="echo every serial line: 'rx OK <line>' when parsed, "
                         "'rx ??? <line>' when the format did not match")
    a = ap.parse_args()
    global DEBUG
    DEBUG = a.debug

    db_init()
    print("=" * 58)
    print("  Smart Ladder - PC bridge")
    print("  db       : %s" % DB_PATH)
    print("=" * 58)

    if not a.no_serial:
        port = a.com or autodetect()
        if port:
            threading.Thread(target=serial_worker, args=(port, a.baud), daemon=True).start()
        else:
            print("  [!] no Arduino found - serving static demo data")
            print("      plug the board in, or pass --com COMx")
    time.sleep(1.0)

    url = "http://127.0.0.1:%d/" % a.port
    print("  dashboard: %s" % url)
    print("=" * 58, flush=True)

    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    srv = ThreadingHTTPServer(("0.0.0.0", a.port), H)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
