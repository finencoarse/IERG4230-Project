#!/usr/bin/env python3
"""
Smart Ladder - PC bridge server (no WiFi needed).

Reads the Arduino Nano or the ESP8266 security gateway over USB serial,
serves the dashboard, and opens your browser.

    pip install pyserial
    python ladder_server.py            # auto-detects the Arduino COM port
    python ladder_server.py --com COM5 # force a port
    python ladder_server.py --com COM9 --bind 192.168.4.2  # ESP gateway; secure proxy backend
    python ladder_server.py --port 9000 --no-browser
    python ladder_server.py --debug    # echo every raw serial line

Serial line it expects (1 Hz, from SmartLadder.ino on the AVR build):
    L:12.3g R:45.6g Tilt:1.8d H:286.4cm |a|:1.01g Alm:OK link:0
"""
import argparse, json, math, os, random, re, sqlite3, sys, threading, time, webbrowser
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
  .pill.floor{background:#132a45;color:#93c5fd;}
  button.mini{padding:2px 8px;font-size:11px;line-height:1.2;border-radius:5px;
    background:#0f172a;border:1px solid #24304a;color:#93c5fd;cursor:pointer;}
  button.mini:hover{background:#1e293b;border-color:#38bdf8;}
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
  canvas{width:100%;background:#0a1020;border-radius:8px;border:1px solid #24304a;}
  #map{height:475px;}
  #elev{height:380px;}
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
    <div class="fake" style="margin:10px 0 4px;">Elevation - one dot per ladder at its floor, red band = fire floor range</div>
    <canvas id="elev" width="960" height="380"></canvas>
    <div class="card" style="margin-top:10px;">
      <div class="top" style="margin:0 0 6px;"><b>Fire history</b>
        <span class="fake" id="histSub"></span>
        <span style="margin-left:auto;"></span>
        <button class="mini" onclick="loadHistory()">refresh</button></div>
      <div id="histRows"><div class="fake">loading...</div></div>
    </div>
    <div class="fake" style="display:flex;gap:16px;flex-wrap:wrap;margin-top:8px;font-size:11.5px;line-height:1.7;">
      <span><b style="color:#ef4444">&#9638;</b> red block = every ladder that reports gas hazard (floor min to max)</span>
      <span><b style="color:#fca5a5">&#9679;</b> brightest red = most serious / estimated fire floor (smoke-weighted)</span>
      <span><b style="color:#fecaca">SW &#8593;</b> = spread direction, horizontal bearing + up/down combined (the gradient leans that way)</span>
      <span><b style="color:#fb923c">&#8661;</b> N floors = gap between lowest and highest hazard</span>
      <span><b style="color:#ef4444">&#9679;</b> ladder in gas hazard</span>
      <span><b style="color:#fbbf24">&#9679;</b> alerted (neighbour hazard) &nbsp; <b style="color:#38bdf8">&#9679;</b> normal</span>
    </div>
  </div>

  <div class="card" style="margin-top:10px;">
    <b>Demo Controls</b>
    <div class="fake" style="margin:4px 0;">Ladder 1 = real sensors. Ladders 2-3 are simulated - open their dashboard to edit values.</div>
    <button class="red" onclick="presetFire()">Simulate Fire</button>
    <button class="ghost" onclick="postCmd('/api/gas?s1=10&c1=420&s2=15&c2=430&s3=12&c3=410')">Reset Gas</button>
    <button class="ghost" onclick="postCmd('/api/peer_alert?clear=1')">Clear Peer Alert</button>
    <div class="fake" style="margin:8px 0 0;">Floor arrows are on each ladder card (simulated barometer).</div>
    <div style="margin:10px 0 0;font:12px/1.6 ui-monospace,Consolas,monospace;color:#7f9dc0;
                background:#0b1420;border:1px dashed #24304a;border-radius:6px;padding:6px 10px;display:inline-block;">
      &#9000; keys: <b>F</b> fall &nbsp; <b>O</b> overload &nbsp; <b>U</b> unbalance &nbsp;
      <b>T</b> tilt &nbsp;|&nbsp; <b>A</b> ack &nbsp; <b>X</b> clear
    </div>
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
  <button class="red hidden" id="dClearLog" onclick="clearLog()">Clear Log + Life</button>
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
let lastStatus = null;
let REPLAY = {id:null, pts:[], i:0, timer:null};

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
  lastStatus = d;

  const rows = [{
    id:d.id, real:true, floor:d.floor, reg:d.floor_registry,
    pres:(d.baro ? d.baro.pressure_pa / 1000 : 0),
    code:d.alarm.code, total:d.weight.total_g, life:d.life,
    tilt:d.height.tilt_deg, h:d.height.cm, extra:d.height.accel_g.toFixed(2)+' g',
    roll1:d.height.roll1_deg, pitch1:d.height.pitch1_deg,
    roll2:d.height.roll2_deg, pitch2:d.height.pitch2_deg
  }];
  d.peers.forEach(p => rows.push({
    id:p.id, real:false, floor:p.floor, reg:p.floor_registry,
    pres:(p.pressure_pa || 0) / 1000,
    code:p.status, total:p.total_g, life:p.life,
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
        '<span class="pill floor">' + r.floor + 'F</span>' +
        '<span class="pill ' + pillClass(r.code) + '">' + r.code + '</span></div>' +
      '<div class="row"><span class="k">Total weight</span><span>' + r.total.toFixed(0) + ' g</span></div>' +
      '<div class="row"><span class="k">Tilt</span><span>' + r.tilt.toFixed(1) + '&deg;</span></div>' +
      (r.real ? '<div class="row"><span class="k">Accel #1</span><span>' + (r.roll1 == null ? '--' : r.roll1.toFixed(1) + '&deg; / ' + r.pitch1.toFixed(1) + '&deg;') + '</span></div>' +
                '<div class="row"><span class="k">Accel #2</span><span>' + (r.roll2 == null ? '--' : r.roll2.toFixed(1) + '&deg; / ' + r.pitch2.toFixed(1) + '&deg;') + '</span></div>' : '') +
      '<div class="row"><span class="k">Height</span><span>' + (r.h > 0 ? r.h.toFixed(0) + ' cm' : '--') + '</span></div>' +
      '<div class="row"><span class="k">Pressure</span><span>' + r.pres.toFixed(2) + ' kPa</span></div>' +
      '<div class="row"><span class="k">Position</span><span>' +
        '<button class="mini" title="move 5 m west (Shift = 25 m)" onclick="event.stopPropagation();movePos(\'' + r.id + '\',event.shiftKey?-25:-5,0)">&#9664;</button> ' +
        '<button class="mini" title="move 5 m east (Shift = 25 m)" onclick="event.stopPropagation();movePos(\'' + r.id + '\',event.shiftKey?25:5,0)">&#9654;</button>' +
      '</span></div>' +
      '<div class="row"><span class="k">Life</span><span>' +
        (r.life && r.life.used_pct != null
          ? r.life.used_pct.toFixed(1) + '% used &middot; ' + r.life.recommendation
          : '&mdash;') +
      '</span></div>' +
      '<div class="row"><span class="k">Floor</span><span>' + r.floor + 'F ' +
        '<button class="mini" title="move down one floor" onclick="event.stopPropagation();moveFloor(\'' + r.id + '\',-1)">&#9660;</button> ' +
        '<button class="mini" title="move up one floor" onclick="event.stopPropagation();moveFloor(\'' + r.id + '\',1)">&#9650;</button>' +
      '</span></div>' +
      '<div class="row"><span class="k">' + (r.real ? 'Accel' : 'Smoke / CO2') + '</span><span>' + r.extra + '</span></div>' +
      '<div class="fake" style="margin-top:6px;">' + (r.real ? 'REAL sensors' : 'SIMULATED - editable') + ' &rarr; view</div>' +
    '</div>').join('');
  if (fleetHtml !== lastFleetHtml){ $('fleetCards').innerHTML = fleetHtml; lastFleetHtml = fleetHtml; }

  $('fireInfo').textContent = d.fire.active
    ? 'Fire Src: (' + d.fire.lat.toFixed(5) + ', ' + d.fire.lng.toFixed(5) + ')'
      + ' | Dir ' + (d.fire.spread3d||'-')
      + ' | Floor ' + (d.fire.floor||0).toFixed(1) + 'F (' + d.fire.floor_min + 'F-' + d.fire.floor_max + 'F)'
      + ' | ' + d.fire.ladders + ' ladder(s), ' + (d.fire.smoke||0).toFixed(0) + ' ppm'
      + (d.fire.fires.length > 1 ? '  |  ' + d.fire.fires.length + ' separate fires' : '')
      + ' | r ' + (d.fire.radius_m||0).toFixed(0) + ' m'
      + (d.fire.speed_m_min > 1 ? ' | ' + d.fire.speed_m_min.toFixed(0) + ' m/min' : '')
      + (d.fire.eta_min ? ' | ETA ' + d.fire.eta_min + ' min -> ' + d.fire.eta_floor + 'F' : '')
      + (d.fire.clearing_s ? ' | CLEARING in ' + d.fire.clearing_s + ' s' : '')
    : 'Fire Est: None | Spread: Normal';
  drawMap(d);
  drawElev(d);
}

function drawMap(d){
  const cv = $('map'), ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, cv.width, cv.height);
  const gasRed = '#ef4444';
  const nodes = [{id:d.id, lat:d.lat, lng:d.lng,
                  color:(d.alarm.active || d.gas.hazard) ? '#f87171' : '#34d399'}];
  d.peers.forEach(p => nodes.push({id:p.id, lat:p.lat, lng:p.lng,
                                   color:p.hazard ? gasRed : (p.alert ? '#fbbf24' : '#38bdf8')}));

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
  /* (r) replay overlay: the stored track of an old episode */
  if (REPLAY.id && REPLAY.pts.length){
    const upto = Math.min(REPLAY.i, REPLAY.pts.length);
    ctx.save();
    ctx.setLineDash([4,3]); ctx.strokeStyle = 'rgba(251,191,36,0.9)'; ctx.lineWidth = 2;
    ctx.beginPath();
    for (let i = 0; i < upto; i++){
      const q = toXY(REPLAY.pts[i].lat, REPLAY.pts[i].lng);
      if (i === 0) ctx.moveTo(q[0], q[1]); else ctx.lineTo(q[0], q[1]);
    }
    ctx.stroke(); ctx.restore();
    const cur = REPLAY.pts[Math.max(0, upto - 1)];
    const q = toXY(cur.lat, cur.lng);
    ctx.fillStyle = '#fbbf24';
    ctx.beginPath(); ctx.arc(q[0], q[1], 6, 0, 6.28); ctx.fill();
    ctx.fillStyle = '#fde68a'; ctx.font = '11px sans-serif';
    ctx.fillText('REPLAY ' + upto + '/' + REPLAY.pts.length +
                 (cur.floor != null ? '  ' + cur.floor.toFixed(1) + 'F' : ''), q[0] + 12, q[1] - 9);
  }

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

    /* (b2) every OTHER fire gets its own marker - a multi-fire site must not
       look like one blended blob on the plan view */
    (d.fire.fires || []).forEach((c, ci) => {
      if (ci === 0) return;                       // the primary is drawn below
      const q = toXY(c.lat, c.lng);
      ctx.save();
      ctx.strokeStyle = '#fb923c'; ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(q[0] - 10, q[1]); ctx.lineTo(q[0] + 10, q[1]);
      ctx.moveTo(q[0], q[1] - 10); ctx.lineTo(q[0], q[1] + 10);
      ctx.stroke();
      ctx.setLineDash([3,5]); ctx.strokeStyle = 'rgba(251,146,60,0.55)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(q[0], q[1], Math.max(14, c.radius_m || 14), 0, 6.28); ctx.stroke();
      ctx.restore();
      ctx.fillStyle = '#fdba74'; ctx.font = 'bold 11px sans-serif';
      ctx.fillText('FIRE #' + (ci + 1) + '  ' + c.floor.toFixed(1) + 'F',
                   q[0] + 14, q[1] - 10);
      ctx.fillStyle = 'rgba(253,186,116,0.85)'; ctx.font = '10px sans-serif';
      ctx.fillText(c.ids.join(' + '), q[0] + 14, q[1] + 4);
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

    /* (c2) uncertainty radius: how far the estimate could be off */
    if (d.fire.radius_m > 1){
      const img = toXY(d.fire.lat, d.fire.lng);
      const scale = Math.max(0.5, Math.abs(toXY(d.fire.lat, d.fire.lng + 0.001)[0] - img[0]) / 0.001);
      ctx.save();
      ctx.setLineDash([3,5]); ctx.strokeStyle = 'rgba(248,113,113,0.45)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(img[0], img[1], d.fire.radius_m * scale, 0, 6.28); ctx.stroke();
      ctx.restore();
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
    ctx.fillText('SRC x' + d.fire.ladders + '  ' + (d.fire.spread3d || d.fire.spread), f[0]-40, f[1]-46);
    ctx.fillStyle = 'rgba(148,163,184,0.9)'; ctx.font = '10px sans-serif';
    ctx.fillText(path.length + ' track pts', f[0]-34, f[1]-34);
  }
}


/* ---------------- elevation view (the third dimension) ---------------- */
function drawElev(d){
  const cv = $('elev'), ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, cv.width, cv.height);

  const nodes = [{id:d.id, lng:d.lng, floor:d.floor,
                  color:(d.alarm.active || d.gas.hazard) ? '#f87171' : '#34d399'}];
  d.peers.forEach(p => nodes.push({id:p.id, lng:p.lng, floor:p.floor,
                                   color:p.hazard ? '#ef4444' : (p.alert ? '#fbbf24' : '#38bdf8'),
                                   smoke:p.smoke}));
  const sorted = nodes.slice().sort((a,b) => a.lng - b.lng);
  const fl = nodes.map(n => n.floor);
  if (d.fire.active) fl.push(d.fire.floor, d.fire.floor_min, d.fire.floor_max);
  const lo = Math.max(0, Math.floor(Math.min.apply(null, fl)) - 1);
  const hi = Math.ceil(Math.max.apply(null, fl)) + 1;
  const L = 92, R = cv.width - 170, T = 18, B = cv.height - 30;
  const span = Math.max(1, hi - lo);
  const yAt = f => B - ((f - lo) / span) * (B - T);
  /* x follows the real longitude, so moving a ladder east/west shows up here
     (it used to be evenly spaced by sort order, which ignored the movement) */
  const lnMin = Math.min.apply(null, sorted.map(n => n.lng));
  const lnMax = Math.max.apply(null, sorted.map(n => n.lng));
  const lnSpan = (lnMax - lnMin) || 1e-6;
  const xAt = id => {
    const n = sorted.find((q) => q.id === id);
    if (!n || lnMax === lnMin) {                       // all on one line: even spacing
      const i = sorted.findIndex(q => q.id === id);
      return L + 46 + (i * (R - L - 92)) / Math.max(1, (sorted.length - 1));
    }
    return L + 46 + ((n.lng - lnMin) / lnSpan) * (R - L - 92);
  };

  /* building shell */
  ctx.fillStyle = 'rgba(30,41,59,0.45)';
  ctx.fillRect(L, yAt(hi), R - L, B - yAt(hi));
  ctx.strokeStyle = '#2c3b57'; ctx.lineWidth = 1;
  ctx.strokeRect(L, yAt(hi), R - L, B - yAt(hi));

  /* floor slabs */
  ctx.font = '10px sans-serif';
  for (let f = lo; f <= hi; f++){
    const y = yAt(f);
    ctx.strokeStyle = f === 0 ? '#3b4b6b' : 'rgba(44,59,87,0.9)';
    ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(R, y); ctx.stroke();
    ctx.fillStyle = '#64748b'; ctx.textAlign = 'right';
    ctx.fillText(f + 'F', L - 10, y + 3);
  }
  ctx.textAlign = 'left';

  /* ---- hazard blocks: ONE PER FIRE (two separate fires = two boxes) ---- */
  let fx = null, fy = null;
  if (d.fire.active){
    const clusters = (d.fire.fires && d.fire.fires.length)
      ? d.fire.fires
      : [{ids: (d.fire.sources || []).map(s => s.id), floor: d.fire.floor,
          floor_min: d.fire.floor_min, floor_max: d.fire.floor_max, smoke: d.fire.smoke}];

    clusters.forEach((c, ci) => {
      const ids = c.ids || [];
      const mem = nodes.filter(n => ids.indexOf(n.id) >= 0);
      if (!mem.length) return;

      const hx  = mem.map(n => xAt(n.id));
      const fls = mem.map(n => n.floor);
      const fmin = Math.min.apply(null, fls), fmax = Math.max.apply(null, fls);
      /* a one-floor fire must still be a readable box, so enforce a minimum
         size and keep it centred on the affected ladders */
      const midX = (Math.min.apply(null, hx) + Math.max.apply(null, hx)) / 2;
      const w = Math.max(110, (Math.max.apply(null, hx) - Math.min.apply(null, hx)) + 60);
      const x1 = Math.max(L + 3, midX - w / 2);
      const x2 = Math.min(R - 3, x1 + w);
      const midY = (yAt(fmax) + yAt(fmin)) / 2;
      const h = Math.max(30, Math.abs(yAt(fmin) - yAt(fmax)) + 16);
      const y1 = Math.max(T + 2, midY - h / 2);
      const y2 = Math.min(B, y1 + h);

      /* this cluster's own smoke-weighted centre */
      let sw = 0, ax = 0;
      mem.forEach((n, i) => { const q = (n.smoke || 1); sw += q; ax += q * hx[i]; });
      const cx = sw > 0 ? ax / sw : (x1 + x2) / 2;
      const cy = yAt(c.floor != null ? c.floor : (fmin + fmax) / 2);
      if (ci === 0){ fx = cx; fy = cy; }

      ctx.save();
      ctx.beginPath(); ctx.rect(x1, y1, w, h); ctx.clip();

      /* intensity: brightest red at this fire's estimated source */
      const rad = Math.max(w, h) * 0.52;
      const g = ctx.createRadialGradient(cx, cy, 3, cx, cy, rad);
      g.addColorStop(0.00, 'rgba(248,113,113,0.92)');
      g.addColorStop(0.22, 'rgba(239,68,68,0.62)');
      g.addColorStop(0.50, 'rgba(185,28,28,0.34)');
      g.addColorStop(0.78, 'rgba(127,29,29,0.16)');
      g.addColorStop(1.00, 'rgba(127,29,29,0.05)');
      ctx.fillStyle = g; ctx.fillRect(x1, y1, w, h);

      /* direction wash, primary fire only */
      if (ci === 0){
        const B2V = {N:[0,-1], NE:[0.7,-0.7], E:[1,0], SE:[0.7,0.7],
                     S:[0,1],  SW:[-0.7,0.7], W:[-1,0], NW:[-0.7,-0.7]};
        let vx = 0, vy = 0;
        const hv = B2V[d.fire.spread];
        if (hv){ vx += hv[0]; vy += hv[1] * 0.6; }
        if (d.fire.vert === 'UP')   vy -= 0.9;
        if (d.fire.vert === 'DOWN') vy += 0.9;
        const mag = Math.hypot(vx, vy);
        if (mag > 0.01){
          vx /= mag; vy /= mag;
          const reach = Math.max(w, h) * 0.55;
          const lg = ctx.createLinearGradient(cx - vx*reach, cy - vy*reach,
                                              cx + vx*reach, cy + vy*reach);
          lg.addColorStop(0.0, 'rgba(239,68,68,0.00)');
          lg.addColorStop(0.6, 'rgba(239,68,68,0.10)');
          lg.addColorStop(1.0, 'rgba(252,165,165,0.34)');
          ctx.fillStyle = lg; ctx.fillRect(x1, y1, w, h);
        }
      }
      ctx.restore();

      ctx.save();
      ctx.setLineDash([6,4]); ctx.strokeStyle = 'rgba(252,165,165,0.95)'; ctx.lineWidth = 2;
      ctx.strokeRect(x1, y1, w, h);
      ctx.restore();

      ctx.textAlign = 'center'; ctx.font = 'bold 11px sans-serif';
      ctx.fillStyle = 'rgba(252,165,165,0.95)';
      const lbl = (clusters.length > 1 ? 'FIRE #' + (ci + 1) + ' ' : 'FIRE ')
                  + (c.floor != null ? c.floor.toFixed(1) : '?') + 'F'
                  + (ci === 0 ? '  ' + (d.fire.spread3d || d.fire.vert) : '')
                  + '   (' + fmin + 'F-' + fmax + 'F)';
      const tw = ctx.measureText(lbl).width;
      let lx = (x1 + x2) / 2;                                  // keep it on canvas
      lx = Math.max(L + tw / 2 + 4, Math.min(R - tw / 2 - 4, lx));
      let ly = y1 - 7;
      if (ly < T + 12) ly = Math.min(B - 6, y2 + 16);          // no room above -> below
      ctx.fillText(lbl, lx, ly);
      ctx.textAlign = 'left';
    });
  }

  /* ladders: dot + id + floor */
  nodes.forEach(n => {
    const x = xAt(n.id), y = yAt(n.floor);
    ctx.save();
    ctx.setLineDash([2,4]); ctx.strokeStyle = 'rgba(148,163,184,0.20)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, y + 9); ctx.lineTo(x, B); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = n.color;
    ctx.beginPath(); ctx.arc(x, y, 7, 0, 6.28); ctx.fill();
    ctx.fillStyle = n.color; ctx.globalAlpha = 0.25;
    ctx.beginPath(); ctx.arc(x, y, 13, 0, 6.28); ctx.fill(); ctx.globalAlpha = 1;
    ctx.fillStyle = '#e2e8f0'; ctx.font = '11px sans-serif';
    ctx.fillText(n.id, x + 16, y - 1);
    ctx.fillStyle = '#94a3b8'; ctx.font = '10px sans-serif';
    ctx.fillText(n.floor + 'F', x + 16, y + 12);
  });

  /* floor gap annotation on the right edge */
  if (d.fire.active && d.fire.floor_max > d.fire.floor_min){
    const yTop = yAt(d.fire.floor_max), yBot = yAt(d.fire.floor_min);
    const xa = R + 22;
    ctx.strokeStyle = 'rgba(248,113,113,0.85)'; ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(xa, yTop); ctx.lineTo(xa, yBot);
    ctx.moveTo(xa - 5, yTop + 6); ctx.lineTo(xa, yTop); ctx.lineTo(xa + 5, yTop + 6);
    ctx.moveTo(xa - 5, yBot - 6); ctx.lineTo(xa, yBot); ctx.lineTo(xa + 5, yBot - 6);
    ctx.stroke();
    ctx.fillStyle = '#fca5a5'; ctx.font = '11px sans-serif';
    ctx.fillText((d.fire.floor_max - d.fire.floor_min) + ' floors', xa + 10, (yTop + yBot) / 2 + 4);
  }

  /* nothing is drawn at the hot spot itself: the caption above the block and
     the gradient carry the meaning (no arrow, no crosshair) */
}

async function loadHistory(){
  try{
    const d = await j('/api/fire/history?limit=8');
    const eps = d.episodes || [];
    $('histSub').textContent = eps.length ? eps.length + ' episode(s)' : '';
    $('histRows').innerHTML = eps.length ? eps.map(e => {
      const t = new Date(e.started_ts * 1000).toLocaleString();
      const dur = (e.duration_s != null) ? e.duration_s + ' s' : 'active';
      return '<div class="row" style="align-items:center;gap:8px;">' +
        '<span style="flex:1">' + t + ' &middot; ' + e.ladders_involved + ' ladder(s) &middot; ' +
        (e.centroid_floor != null ? e.centroid_floor.toFixed(1) + 'F' : '-') + ' &middot; ' +
        Math.round(e.peak_smoke_ppm || 0) + ' ppm &middot; ' + dur + ' &middot; ' +
        (e.spread_dir || '-') + (e.spread_vert ? ' ' + e.spread_vert : '') +
        (e.radius_m ? ' &middot; r' + Math.round(e.radius_m) + 'm' : '') + '</span>' +
        '<button class="mini" title="replay this episode" onclick="replayFire(' + e.id + ')">&#9654;</button></div>';
    }).join('') : '<div class="fake">no episodes yet - press Simulate Fire</div>';
  }catch(err){ $('histRows').innerHTML = '<div class="fake">history unavailable</div>'; }
}

function stopReplay(){
  if (REPLAY.timer) clearInterval(REPLAY.timer);
  REPLAY = {id:null, pts:[], i:0, timer:null};
  if (lastStatus){ drawMap(lastStatus); drawElev(lastStatus); }
}

async function replayFire(id){
  stopReplay();
  const d = await j('/api/fire/track?id=' + id);
  if (!d.points || !d.points.length){ return; }
  REPLAY = {id:id, pts:d.points, i:1, timer:null};
  REPLAY.timer = setInterval(() => {
    REPLAY.i++;
    if (REPLAY.i >= REPLAY.pts.length){ clearInterval(REPLAY.timer); REPLAY.timer = null; }
    if (lastStatus){ drawMap(lastStatus); drawElev(lastStatus); }
  }, 320);
}

/* quiet controls: no visible buttons, single key press */
document.addEventListener('keydown', function (ev) {
  const tag = (ev.target && ev.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  const k = ev.key.toLowerCase();
  const map = {f:'FALL', o:'OVERLOAD', u:'UNBALANCE', t:'TILT'};
  if (map[k]) { fetch('/api/sim/alarm?code=' + map[k], {method:'POST'}).then(poll); }
  else if (k === 'a') { fetch('/api/sim/alarm?ack=1', {method:'POST'}).then(poll); }
  else if (k === 'x') { fetch('/api/sim/alarm?clear=1', {method:'POST'}).then(poll); }
});

async function movePos(id, de, dn){
  await fetch('/api/pos?id=' + encodeURIComponent(id) + '&de=' + de + '&dn=' + dn,
              {method:'POST'});
  poll();
}

async function moveFloor(id, d){
  await fetch('/api/floor?id=' + encodeURIComponent(id) + '&d=' + d, {method:'POST'});
  poll();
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
      '<div class="row"><span class="k">Accel #1 roll / pitch</span><span>' + (t.roll1_deg == null ? '--' : t.roll1_deg.toFixed(1) + '&deg; / ' + t.pitch1_deg.toFixed(1) + '&deg;') + '</span></div>' +
      '<div class="row"><span class="k">Accel #2 roll / pitch</span><span>' + (t.roll2_deg == null ? '--' : t.roll2_deg.toFixed(1) + '&deg; / ' + t.pitch2_deg.toFixed(1) + '&deg;') + '</span></div>' +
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
        '<div class="row"><span class="k">Floor</span><input id="f_floor" type="number" step="1" value="' + (d.floor || 1) + '"></div>' +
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
  const q = 'floor=' + (+$('f_floor').value) +
            '&wl=' + (+$('f_wl').value) + '&wr=' + (+$('f_wr').value) +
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
async function clearLog(){ if(!confirm('Clear the event log and reset lifetime Damage Units for this ladder?')) return; await fetch('/api/log/clear', {method:'POST'}); loadReal(); }

/* ---------------- poll loop ---------------- */
function poll(){
  if ($('view-fleet').classList.contains('hidden')) loadDetail();
  else loadFleet();
}
setInterval(poll, 1500);
setInterval(function(){ if (lastStatus && !$('view-fleet').classList.contains('hidden')) loadHistory(); }, 10000);
loadHistory();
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
            h_valid=False, roll1=None, pitch1=None, roll2=None, pitch2=None)
REAL_LOG = []          # [{"ts":epoch,"up":ms,"c":code,"w":..,"tilt":..,"h":..,"fall":..}]
PEERS = {
    "LADDER-02": dict(id="LADDER-02", lat=22.4201, lng=114.2076, floor=5, wl=120.0, wr=118.0,
                      tilt=2.0, h=180.0, s=15.0, c=430.0, alert=False,
                      log=[{"up": 1200, "c": "OK"}]),
    "LADDER-03": dict(id="LADDER-03", lat=22.4191, lng=114.2082, floor=9, wl=90.0, wr=95.0,
                      tilt=1.0, h=150.0, s=12.0, c=410.0, alert=False,
                      log=[{"up": 1300, "c": "OK"}]),
}
GAS1 = dict(smoke=10.0, co2=420.0)
REAL_FLOOR = 2          # registry value (installation record)

# ---------------------------------------------------------------------
#  Floor estimation - simulated barometer
#  A real build fits a BMP280: pressure drops ~12 Pa per metre, so one
#  3.3 m storey is ~40 Pa. We synthesise that pressure from the ladder's
#  simulated position, then recover the floor through the same formula the
#  hardware path would use (44330 mbar formula + hysteresis). Swapping the
#  simulation for a BMP280 is a one-line change in read_pressure().
# ---------------------------------------------------------------------
P0_PA = 101325.0            # sea-level reference
PA_PER_M = 12.0             # pressure gradient at ~20 C
FLOOR_M = 3.3               # storey height in metres
FLOOR_HYST = 0.5            # floors of dead-band before the estimate moves
FLOOR_CONFIRM = 2           # consecutive polls needed to accept a new floor
FLOOR_SIM = {}              # lid -> {"pos": int, "est": float, "cand": int, "n": int}


def floor_state(lid, start):
    st = FLOOR_SIM.get(lid)
    if st is None:
        st = dict(pos=int(start), est=float(start), cand=None, n=0)
        FLOOR_SIM[lid] = st
    return st


def read_pressure(floor_pos):
    """Simulated BMP280 reading (Pa) for a ladder standing on `floor_pos`."""
    return P0_PA - (floor_pos - 1) * FLOOR_M * PA_PER_M + random.uniform(-1.5, 1.5)


def pressure_to_alt(p):
    return 44330.0 * (1.0 - (p / P0_PA) ** (1.0 / 5.255))


def estimate_floor(lid, floor_pos):
    """pressure -> altitude -> floor, with a dead-band and N-poll confirmation."""
    st = floor_state(lid, floor_pos)
    st["pos"] = int(floor_pos)
    p = read_pressure(st["pos"])
    alt = pressure_to_alt(p)
    raw = 1.0 + alt / FLOOR_M                     # continuous floor
    cand = int(round(raw))
    if abs(raw - st["est"]) >= FLOOR_HYST:
        if cand == st["cand"]:
            st["n"] += 1
        else:
            st["cand"], st["n"] = cand, 1
        if st["n"] >= FLOOR_CONFIRM:
            st["est"] = float(cand)
            st["cand"], st["n"] = None, 0
    else:
        st["cand"], st["n"] = None, 0
    return dict(floor_est=st["est"], floor_raw=round(raw, 2), pressure_pa=round(p, 1),
                alt_m=round(alt, 2), floor_src="sim-baro")


POS_SIM = {}          # lid -> {"lat":..,"lng":..} once a ladder has been moved

# ---------------------------------------------------------------------
#  Simulated alarm (bench has no hardware)
#  Kept deliberately quiet: no visible "simulate" button, triggered by a
#  single key press. DISCLOSE IT when presenting - it is an injected input,
#  not a real sensor event.
# ---------------------------------------------------------------------
ACK_ESCALATE_S = 15.0
SIM_ALARM = {"code": None, "since": 0.0, "acked": False, "acked_at": None,
             "escalated": False, "lid": "LADDER-01"}
ALARM_CODES = ("FALL", "OVERLOAD", "UNBALANCE", "TILT")


def alarm_view(alive):
    """Alarm block of /api/status: simulated state wins over the serial state."""
    now = time.time()
    if SIM_ALARM["code"]:
        esc = (not SIM_ALARM["acked"]) and (now - SIM_ALARM["since"] >= ACK_ESCALATE_S)
        if esc and not SIM_ALARM["escalated"]:
            SIM_ALARM["escalated"] = True
            db_sim_event(SIM_ALARM["code"], escalated=1)
        return {"code": SIM_ALARM["code"], "active": True, "acked": SIM_ALARM["acked"],
                "escalated": SIM_ALARM["escalated"], "since": int(SIM_ALARM["since"]),
                "acked_at": SIM_ALARM["acked_at"], "sim": True}
    return {"code": REAL["code"] if alive else "NO SERIAL",
            "active": REAL["code"] != "OK", "acked": False, "escalated": False,
            "since": None, "acked_at": None, "sim": False}


def db_sim_event(code, acked=0, escalated=0, ack_ts=None):
    """Write an injected alarm into `events` so the audit trail stays real."""
    try:
        con = db_connect()
        try:
            con.execute("INSERT INTO events (ladder_id,ts,code,weight_g,tilt_deg,height_cm,"
                        "fall,acked,ack_ts,raw) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (SIM_ALARM["lid"], int(time.time()), code, REAL["wl"] + REAL["wr"],
                         REAL["tilt"], REAL["h"] if REAL["h_valid"] else None,
                         1 if code == "FALL" else 0, acked, ack_ts, "simulated"))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error:
        pass


def pos_of(lid):
    """Current horizontal position: simulation override, else the registry value."""
    st = POS_SIM.get(lid)
    if st:
        return st["lat"], st["lng"]
    if lid == "LADDER-01":
        return 22.4196, 114.2068
    q = PEERS[lid]
    return q["lat"], q["lng"]


def move_pos(lid, d_east=0.0, d_north=0.0):
    lat, lng = pos_of(lid)
    dlat = d_north / 111320.0
    dlng = d_east / (111320.0 * math.cos(math.radians(lat)))
    POS_SIM[lid] = {"lat": lat + dlat, "lng": lng + dlng}
    return POS_SIM[lid]


def current_floor(lid):
    """What the fire maths uses: the estimate if we have one, else the registry."""
    st = FLOOR_SIM.get(lid)
    if st:
        return st["est"]
    return float(REAL_FLOOR if lid == "LADDER-01" else PEERS[lid]["floor"])
LINE_RE = re.compile(
    r"L:(-?\d+(?:\.\d+)?)g R:(-?\d+(?:\.\d+)?)g Tilt:(-?\d+(?:\.\d+)?)d "
    # The Nano prints link:<error-code>; the ESP gateway forwards telemetry
    # as link:UP/DOWN seq:<n>. Accept both so the PC backend can read the
    # ESP serial directly and the Nano can stay off USB.
    r"H:(--|-?\d+(?:\.\d+)?)cm \|a\|:(\d+(?:\.\d+)?)g Alm:(\S[^|]*?) "
    r"link:(?:\d+|UP|DOWN)(?: seq:\d+)?")
ACCEL_RE = re.compile(
    r" A1:(--|-?\d+(?:\.\d+)?),(--|-?\d+(?:\.\d+)?) "
    r"A2:(--|-?\d+(?:\.\d+)?),(--|-?\d+(?:\.\d+)?)")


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
PREV_FLOOR = {"f": None, "v": None}
FIRE_PATH = []          # [{"ts":..,"lat":..,"lng":..,"floor":..}] - centroid track
FIRE_PATH_MAX = 40
MAX_JUMP_M = 40.0        # a bigger jump is a discontinuity, not movement
MAX_SPEED_M_MIN = 120.0  # 2 m/s: above this the track is jitter, not motion

# ---------------------------------------------------------------------
#  Fire estimation
#
#  Everything below runs at most twice a second, no matter how many browsers
#  poll /api/status: the estimate used to be recomputed inside the request,
#  so two clients consumed each other's transitions and the spread flipped.
#
#  Model
#    raw        smoke ppm / CO2 ppm reported by each ladder
#    baseline   noise-floor tracker per ladder: follows drops instantly and
#               rises at 0.2 %/tick, so a fire that ends clears the baseline
#               while slow drift is ignored
#    excess     max(0, smoke - baseline)   <- what the fire actually adds
#    weight     exponentially decayed mean of excess over the last 2 min
#               (30 s time constant), so a fire that just started dominates
#               and one that was just put out fades instead of snapping to 0
#    hazard     smoothed smoke > 200 ppm or CO2 > 1200 ppm
#    clusters   hazardous ladders closer than 60 m and <= 2 floors apart are
#               treated as ONE fire (a weighted mean would invent a fire
#               between two independent ones)
# ---------------------------------------------------------------------
GAS_HIST = {}                 # lid -> [(ts, smoke, co2), ...]
GAS_HIST_MAX = 240            # ~2 min at 2 Hz
GAS_BASE = {}                 # lid -> noise floor
GAS_EMA = {}                  # lid -> {"sm","co","ts"} asymmetric smoothing
BASE_RISE = 0.002             # 0.2 % per tick towards a higher reading
RISE_TAU_S = 3.0              # how fast the smoothed value follows a rise
FALL_TAU_S = 2.0              # ...and a fall (faster: no stale ghost readings)
HAZ_SMOKE, HAZ_CO2 = 200.0, 1200.0
CLUSTER_M, CLUSTER_FLOORS = 150.0, 10
CLUSTER_PREV = {}      # signature -> last position/direction of that fire
CLUSTER_PATH = {}      # signature -> its own track points
TRACK_WRITTEN = {}     # signature -> how many points are already in the DB    # one building: ladders further apart than
                                         # this (or >10 floors) are separate fires
CLEAR_DELAY_S = 60.0          # all-clear must last this long
FLOOR_GATE_S = 10.0           # freeze a floor estimate while its gas spikes
FLOOR_GATE = {}               # lid -> until_ts
FIRE_STATE = {"data": None, "updated": 0.0, "clear_since": None, "started": None}
_FIRE_LOCK = threading.Lock()

IDLE_FIRE = {"active": False, "lat": 0.0, "lng": 0.0, "spread": "None", "spread3d": "-",
             "ladders": 0, "confidence": 0.0, "smoke": 0.0, "sources": [], "floor": 0.0,
             "floor_min": 0, "floor_max": 0, "vert": "-", "path": [], "prev": None,
             "radius_m": 0.0, "speed_m_min": 0.0, "bearing_deg": 0.0, "eta_min": None,
             "eta_floor": None, "fires": [], "since": None, "clearing_s": 0}


def _dist_m(a, b):
    dn = (a["lat"] - b["lat"]) * 111320.0
    de = (a["lng"] - b["lng"]) * 111320.0 * math.cos(math.radians(a["lat"]))
    return math.hypot(dn, de)


def _track_gas(lid, smoke, co2, now):
    h = GAS_HIST.setdefault(lid, [])
    h.append((now, float(smoke), float(co2)))
    del h[:-GAS_HIST_MAX]
    b = GAS_BASE.get(lid)
    if b is None:
        GAS_BASE[lid] = float(smoke)
    elif smoke < b:
        GAS_BASE[lid] = float(smoke)          # instant drop
    else:
        GAS_BASE[lid] = b + (smoke - b) * BASE_RISE


def _smooth(lid, now, smoke, co2):
    """Asymmetric EMA: follows a real rise with tau=8 s, but drops with tau=3 s.

    A plain mean kept ladders "hazardous" for a minute after the gas was gone
    (the old window still held the spike). Falling faster than rising gives
    hysteresis without ghost fires.
    """
    st = GAS_EMA.get(lid)
    if st is None:
        GAS_EMA[lid] = dict(sm=float(smoke), co=float(co2), ts=now)
        return float(smoke), float(co2)
    dt = max(0.001, now - st["ts"])
    a_s = 1.0 - math.exp(-dt / (RISE_TAU_S if smoke > st["sm"] else FALL_TAU_S))
    a_c = 1.0 - math.exp(-dt / (RISE_TAU_S if co2 > st["co"] else FALL_TAU_S))
    st["sm"] += (smoke - st["sm"]) * a_s
    st["co"] += (co2 - st["co"]) * a_c
    st["ts"] = now
    return st["sm"], st["co"]


def _cluster(haz):
    groups = []
    for pt in haz:
        joined = False
        for g in groups:
            if any(_dist_m(pt, q) <= CLUSTER_M and abs(pt["f"] - q["f"]) <= CLUSTER_FLOORS
                   for q in g):
                g.append(pt); joined = True; break
        if not joined:
            groups.append([pt])
    return groups


def _regress(path):
    """Least-squares velocity over the track: (speed m/min, bearing, floors/min)."""
    pts = path[-20:]
    if len(pts) < 4:
        return 0.0, 0.0, 0.0
    if pts[-1]["ts"] - pts[0]["ts"] < 4.0:   # need a few seconds of history
        return 0.0, 0.0, 0.0
    t0 = pts[0]["ts"]
    xs = [(q["ts"] - t0) for q in pts]
    n = len(pts)
    mx = sum(xs) / n

    def slope(key):
        ys = [q[key] for q in pts]
        my = sum(ys) / n
        den = sum((x - mx) ** 2 for x in xs) or 1e-9
        return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den

    vlat, vlng, vfl = slope("lat"), slope("lng"), slope("floor")
    mn = vlat * 111320.0
    me = vlng * 111320.0 * math.cos(math.radians(pts[-1]["lat"]))
    speed = math.hypot(mn, me) * 60.0
    if speed > MAX_SPEED_M_MIN:        # noisy / merged clusters, do not trust it
        return 0.0, 0.0, 0.0
    brg = (math.degrees(math.atan2(me, mn)) + 360.0) % 360.0 if speed > 0.01 else 0.0
    return speed, brg, vfl * 60.0


def compute_fire(now):
    p1 = pos_of("LADDER-01")
    pts = [dict(id="LADDER-01", lat=p1[0], lng=p1[1], s=GAS1["smoke"], c=GAS1["co2"])]
    for q in PEERS.values():
        pp = pos_of(q["id"])
        pts.append(dict(id=q["id"], lat=pp[0], lng=pp[1], s=q["s"], c=q["c"]))

    for q in pts:
        _track_gas(q["id"], q["s"], q["c"], now)
        gate = FLOOR_GATE.get(q["id"], 0.0)
        # gas gating: a spike that coincides with a jump in the barometer is the
        # fire itself distorting the pressure reading, so keep the last floor
        if q["s"] - (GAS_BASE.get(q["id"]) or 0.0) > 300.0:
            FLOOR_GATE[q["id"]] = now + FLOOR_GATE_S
        q["f"] = current_floor(q["id"])

    haz, out_src = [], []
    for q in pts:
        sm, co = _smooth(q["id"], now, q["s"], q["c"])
        base = GAS_BASE.get(q["id"]) or 0.0
        excess = max(0.0, sm - base)
        q["sm"], q["co"], q["base"], q["excess"] = sm, co, base, excess
        out_src.append(dict(id=q["id"], lat=q["lat"], lng=q["lng"], floor=q["f"],
                            smoke=round(q["s"], 1), smoothed=round(sm, 1),
                            baseline=round(base, 1), excess=round(excess, 1), co2=round(q["c"], 1)))
        if sm > HAZ_SMOKE or co > HAZ_CO2:
            haz.append(q)

    if not haz:
        if FIRE_STATE["clear_since"] is None:
            FIRE_STATE["clear_since"] = now
        left = CLEAR_DELAY_S - (now - FIRE_STATE["clear_since"])
        prev = FIRE_STATE["data"]
        if prev and prev.get("active") and left > 0:
            keep = dict(prev)
            keep.update(clearing_s=round(left, 1), ladders=0, fires=[],
                        smoke=0.0, vert="-", spread3d="CLEARING")
            return keep
        PREV_FIRE.update(lat=None, lng=None, dir=None)
        PREV_FLOOR.update(f=None, v=None)
        FIRE_PATH.clear()
        CLUSTER_PREV.clear(); CLUSTER_PATH.clear()
        FIRE_STATE["started"] = None
        d = dict(IDLE_FIRE); d["sources"] = out_src
        return d

    FIRE_STATE["clear_since"] = None
    if FIRE_STATE["started"] is None:
        FIRE_STATE["started"] = now

    groups = _cluster(haz)
    fires = []
    for g in groups:
        sw = sum(q["excess"] or 1.0 for q in g)
        sw = sw or len(g)
        lat = sum((q["excess"] or 1.0) * q["lat"] for q in g) / sw
        lng = sum((q["excess"] or 1.0) * q["lng"] for q in g) / sw
        wf = sum((q["excess"] or 1.0) * q["f"] for q in g) / sw
        rms = math.sqrt(sum((q["excess"] or 1.0) * _dist_m({"lat": lat, "lng": lng}, q) ** 2
                            for q in g) / sw)
        fires.append(dict(lat=lat, lng=lng, floor=wf, smoke=sum(q["sm"] for q in g),
                          ladders=len(g), radius_m=round(max(5.0, rms), 1),
                          ids=[q["id"] for q in g]))
    fires.sort(key=lambda f: f["smoke"], reverse=True)

    # each fire gets its own bearing / floor trend / track, so two fires in two
    # places are two independent histories (not one blended centroid)
    for cf in fires:
        sig = "|".join(sorted(cf["ids"]))
        prev = CLUSTER_PREV.get(sig)
        if prev is None:
            cf["spread"], cf["vert"] = "NEW", "-"
        else:
            dn = (cf["lat"] - prev["lat"]) * 111320.0
            de = (cf["lng"] - prev["lng"]) * 111320.0 * math.cos(math.radians(cf["lat"]))
            if math.hypot(dn, de) < 0.5:
                cf["spread"] = prev["dir"] or "STEADY"
            else:
                brg = (math.degrees(math.atan2(de, dn)) + 360.0) % 360.0
                cf["spread"] = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((brg + 22.5) // 45) % 8]
            dz = cf["floor"] - prev["floor"]
            cf["vert"] = ("UP" if dz > 0.15 else "DOWN" if dz < -0.15
                          else (prev["vert"] or "LEVEL"))
        CLUSTER_PREV[sig] = dict(lat=cf["lat"], lng=cf["lng"], floor=cf["floor"],
                                 dir=cf["spread"], vert=cf["vert"])
        path = CLUSTER_PATH.setdefault(sig, [])
        if (not path
                or _dist_m({"lat": cf["lat"], "lng": cf["lng"]},
                           {"lat": path[-1]["lat"], "lng": path[-1]["lng"]}) > 0.5
                or abs(cf["floor"] - path[-1]["floor"]) > 0.15):
            path.append({"ts": int(now), "lat": cf["lat"], "lng": cf["lng"],
                         "floor": cf["floor"], "spread": cf["spread"],
                         "smoke": cf["smoke"]})
            del path[:-FIRE_PATH_MAX]
        cf["path"] = list(path)

    main = fires[0]

    lat, lng, wf = main["lat"], main["lng"], main["floor"]
    sm_total = sum(q["sm"] for q in haz)

    prev = None
    if PREV_FIRE["lat"] is None:
        spread = "NEW"
        PREV_FIRE.update(lat=lat, lng=lng, dir=spread)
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

    if FIRE_PATH:
        last = FIRE_PATH[-1]
        jump = _dist_m({"lat": lat, "lng": lng}, {"lat": last["lat"], "lng": last["lng"]})
        if jump > MAX_JUMP_M or abs(wf - last.get("floor", wf)) > 3.0:
            FIRE_PATH.clear()          # the source changed identity: new track
        elif jump <= 0.5 and abs(wf - last.get("floor", wf)) <= 0.15:
            pass                       # no real movement, keep the track as is
        else:
            FIRE_PATH.append({"ts": int(now), "lat": lat, "lng": lng, "floor": wf})
            del FIRE_PATH[:-FIRE_PATH_MAX]
    else:
        FIRE_PATH.append({"ts": int(now), "lat": lat, "lng": lng, "floor": wf})

    if PREV_FLOOR["f"] is None:
        vert = "-"
        PREV_FLOOR.update(f=wf, v=vert)
    else:
        dz = wf - PREV_FLOOR["f"]
        if dz > 0.15:
            vert = "UP";   PREV_FLOOR.update(f=wf, v=vert)
        elif dz < -0.15:
            vert = "DOWN"; PREV_FLOOR.update(f=wf, v=vert)
        else:
            vert = PREV_FLOOR["v"] or "LEVEL"

    arrow = {"UP": "\u2191", "DOWN": "\u2193", "LEVEL": "\u2192"}.get(vert, "")
    base_dir = spread if spread not in ("NEW", "STEADY", "None") else ""
    if base_dir and arrow:
        spread3d = base_dir + " " + arrow
    elif base_dir:
        spread3d = base_dir
    elif arrow:
        spread3d = arrow + " " + vert
    else:
        spread3d = spread if spread not in ("None", "") else "-"

    speed, bearing, fl_per_min = _regress(FIRE_PATH)
    eta_min = eta_floor = None
    if 0.02 < abs(fl_per_min) < 4.0:
        nxt = math.ceil(wf + 0.5) if fl_per_min > 0 else math.floor(wf - 0.5)
        if nxt != int(round(wf)):
            eta_min = round(abs(nxt - wf) / abs(fl_per_min), 1)
            eta_floor = int(nxt)

    conf = round(min(1.0, len(haz) / 2.0) * min(1.0, sm_total / 400.0), 2)

    return {"active": True, "lat": lat, "lng": lng, "spread": spread, "spread3d": spread3d,
            "ladders": len(haz), "confidence": conf, "smoke": round(sm_total, 1),
            "floor": round(wf, 2),
            "floor_min": min(q["f"] for q in haz if q["id"] in main["ids"]),
            "floor_max": max(q["f"] for q in haz if q["id"] in main["ids"]), "vert": vert,
            "radius_m": main["radius_m"], "speed_m_min": round(speed, 1),
            "bearing_deg": round(bearing, 0), "eta_min": eta_min, "eta_floor": eta_floor,
            "fires": [{"lat": round(f["lat"], 6), "lng": round(f["lng"], 6),
                       "floor": round(f["floor"], 2), "smoke": round(f["smoke"], 0),
                       "ladders": f["ladders"], "radius_m": f["radius_m"],
                       "ids": f["ids"], "spread": f["spread"], "vert": f["vert"],
                       "path": f["path"]} for f in fires],
            "sources": out_src, "path": list(FIRE_PATH), "prev": prev,
            "since": int(FIRE_STATE["started"] or now), "clearing_s": 0}


def current_fire():
    """Rate-limited read: at most one computation per 500 ms, whatever the load."""
    with _FIRE_LOCK:
        now = time.time()
        if FIRE_STATE["data"] is None or now - FIRE_STATE["updated"] >= 0.5:
            FIRE_STATE["data"] = compute_fire(now)
            FIRE_STATE["updated"] = now
        d = dict(FIRE_STATE["data"])
        d["sources"] = list(d.get("sources") or [])
        d["path"] = list(d.get("path") or [])
        d["fires"] = list(d.get("fires") or [])
        return d


def fire_estimate():
    return current_fire()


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
    ma = ACCEL_RE.search(line)
    if ma:
        REAL["roll1"] = None if ma.group(1) == "--" else float(ma.group(1))
        REAL["pitch1"] = None if ma.group(2) == "--" else float(ma.group(2))
        REAL["roll2"] = None if ma.group(3) == "--" else float(ma.group(3))
        REAL["pitch2"] = None if ma.group(4) == "--" else float(ma.group(4))
    else:
        REAL["roll1"] = REAL["pitch1"] = REAL["roll2"] = REAL["pitch2"] = None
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
        if "cp210" in blob or "silicon labs" in blob: score += 4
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
  id TEXT PRIMARY KEY, name TEXT, lat REAL, lng REAL, floor INTEGER DEFAULT 1,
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
  height_cm REAL, accel_g REAL, pressure_pa REAL, alt_m REAL, floor_est REAL,
  UNIQUE (ladder_id, ts));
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
  centroid_lat REAL, centroid_lng REAL, centroid_floor REAL, peak_smoke_ppm REAL,
  ladders_involved INTEGER DEFAULT 0, spread_dir TEXT, spread_deg REAL, spread_vert TEXT,
  radius_m REAL, speed_m_min REAL, eta_min REAL,
  confidence REAL, status TEXT DEFAULT 'active');
CREATE TABLE IF NOT EXISTS fire_track (
  id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id INTEGER, ts INTEGER,
  lat REAL, lng REAL, floor REAL, spread_dir TEXT, smoke_ppm REAL,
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
OPEN_EPISODES = {}     # cluster signature -> {"id":..,"lat":..,"lng":..}
LIFE_CACHE = {}        # ladder_id -> {used_pct, du_left, recommendation, ...}


def du_refresh(con):
    """Lifetime damage units, recomputed from the event log.

    No new API and no extra process: every /api/status already writes events,
    so we re-derive `life` from them with one idempotent SQL statement and the
    v_ladder_health view does the rest. Recomputing (instead of adding) means a
    restart, a replayed event or a duplicate row can never double count.
    """
    con.execute("""
        INSERT INTO life (ladder_id, first_ts, last_ts, service_min, falls, overloads,
                          unbal, tilt_events, acks, damage_du, updated_ts)
        SELECT e.ladder_id, MIN(e.ts), MAX(e.ts),
               CAST((MAX(e.ts) - MIN(e.ts)) / 60 AS INTEGER),
               SUM(CASE WHEN e.code LIKE '%FALL%' THEN 1 ELSE 0 END),
               SUM(CASE WHEN e.code LIKE '%OVERLOAD%' THEN 1 ELSE 0 END),
               SUM(CASE WHEN e.code LIKE '%UNBAL%' AND e.code NOT LIKE '%TILT%' THEN 1 ELSE 0 END),
               SUM(CASE WHEN e.code LIKE '%TILT%' THEN 1 ELSE 0 END),
               SUM(COALESCE(e.acked, 0)),
               SUM(CASE WHEN e.code LIKE '%FALL%'     THEN 500
                        WHEN e.code LIKE '%OVERLOAD%' THEN 50
                        WHEN e.code LIKE '%TILT%'     THEN 5
                        WHEN e.code LIKE '%UNBAL%'    THEN 5
                        ELSE 0 END)
               + CAST((MAX(e.ts) - MIN(e.ts)) / 3600 AS INTEGER),
               CAST(strftime('%s','now') AS INTEGER)
        FROM events e
        GROUP BY e.ladder_id
        ON CONFLICT(ladder_id) DO UPDATE SET
            last_ts=excluded.last_ts, service_min=excluded.service_min,
            falls=excluded.falls, overloads=excluded.overloads,
            unbal=excluded.unbal, tilt_events=excluded.tilt_events,
            acks=excluded.acks, damage_du=excluded.damage_du,
            updated_ts=excluded.updated_ts
    """)
    LIFE_CACHE.clear()
    for row in con.execute("SELECT ladder_id, used_pct, du_left, recommendation, damage_du,"
                           " falls, overloads, unbal, tilt_events, service_min"
                           " FROM v_ladder_health"):
        LIFE_CACHE[row[0]] = dict(used_pct=row[1], du_left=row[2], recommendation=row[3],
                                  damage_du=row[4], falls=row[5], overloads=row[6],
                                  unbal=row[7], tilt=row[8], service_min=row[9])


def clear_life_usage(lid):
    """Clear a ladder's saved events and reset its lifetime usage."""
    con = db_connect()
    now = int(time.time())
    try:
        con.execute("DELETE FROM events WHERE ladder_id=?", (lid,))
        con.execute("DELETE FROM daily WHERE ladder_id=?", (lid,))
        con.execute("""
            INSERT INTO life (ladder_id, first_ts, last_ts, service_min, falls,
                              overloads, unbal, tilt_events, escalations, acks,
                              max_load_g, damage_du, updated_ts)
            VALUES (?,?,?,0,0,0,0,0,0,0,0,0,?)
            ON CONFLICT(ladder_id) DO UPDATE SET
                first_ts=excluded.first_ts, last_ts=excluded.last_ts,
                service_min=0, falls=0, overloads=0, unbal=0, tilt_events=0,
                escalations=0, acks=0, max_load_g=0, damage_du=0,
                updated_ts=excluded.updated_ts
        """, (lid, now, now, now))
        con.commit()
        du_refresh(con)   # keep the in-memory Life cards in sync
    except sqlite3.Error as exc:
        print("  [db] clear life: %s" % exc, flush=True)
    finally:
        con.close()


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
    # migrate pre-3D databases in place
    for tbl, col, decl in (("ladders", "floor", "INTEGER DEFAULT 1"),
                           ("ladders", "floor_source", "TEXT"),
                           ("fire_episodes", "centroid_floor", "REAL"),
                           ("fire_episodes", "spread_vert", "TEXT"),
                           ("fire_episodes", "radius_m", "REAL"),
                           ("fire_episodes", "speed_m_min", "REAL"),
                           ("fire_episodes", "eta_min", "REAL"),
                           ("fire_track", "floor", "REAL"),
                           ("samples", "pressure_pa", "REAL"),
                           ("samples", "alt_m", "REAL"),
                           ("samples", "floor_est", "REAL")):
        have = [r[1] for r in con.execute("PRAGMA table_info(%s)" % tbl)]
        if col not in have:
            con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (tbl, col, decl))
    con.execute("UPDATE fire_episodes SET status='cleared', ended_ts=COALESCE(ended_ts,"
                " started_ts + 60) WHERE status='active' AND started_ts < ?",
                (int(time.time()) - 3600,))
    for lid, lat, lng, fl in (("LADDER-01", 22.4196, 114.2068, REAL_FLOOR),
                              ("LADDER-02", 22.4201, 114.2076, 5),
                              ("LADDER-03", 22.4191, 114.2082, 9)):
        con.execute("INSERT OR IGNORE INTO ladders (id,name,lat,lng,floor,floor_source)"
                    " VALUES (?,?,?,?,?,'config')", (lid, lid, lat, lng, fl))
        con.execute("UPDATE ladders SET floor=? WHERE id=? AND (floor IS NULL OR floor=1)", (fl, lid))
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
            b = d.get("baro") or {}
            con.execute("INSERT OR IGNORE INTO samples (ladder_id,ts,weight_g,tilt_deg,"
                        "height_cm,accel_g,pressure_pa,alt_m,floor_est)"
                        " VALUES (?,?,?,?,?,?,?,?,?)",
                        (d["id"], int(now), w["total_g"], h["tilt_deg"],
                         h["cm"] if h["valid"] else None, h["accel_g"],
                         b.get("pressure_pa"), b.get("alt_m"), d.get("floor")))

        if len(REAL_LOG) > DB_LAST["event_idx"]:
            for ev in REAL_LOG[DB_LAST["event_idx"]:]:
                con.execute("INSERT OR IGNORE INTO events (ladder_id,ts,code,weight_g,"
                            "tilt_deg,height_cm,fall,acked,raw) VALUES (?,?,?,?,?,?,?,?,?)",
                            ("LADDER-01", ev.get("ts", int(now)), ev["c"], ev.get("w"),
                             ev.get("tilt"), ev.get("h"), ev.get("fall", 0),
                             ev.get("ack", 0), json.dumps(ev)))
            DB_LAST["event_idx"] = len(REAL_LOG)
        du_refresh(con)

        f = d["fire"]
        # one row per FIRE, not per request: two separate fires in two places
        # must end up as two episodes with their own tracks
        if f["active"] and not f.get("clearing_s"):
            seen = set()
            clusters = f.get("fires") or [dict(ids=["LADDER-01"], lat=f["lat"], lng=f["lng"],
                                               floor=f["floor"], smoke=f["smoke"],
                                               ladders=f["ladders"], radius_m=f.get("radius_m"),
                                               spread=f["spread"], vert=f["vert"],
                                               path=f.get("path") or [])]
            for c in clusters:
                sig = "|".join(sorted(c.get("ids") or ["LADDER-01"]))
                seen.add(sig)
                ep = OPEN_EPISODES.get(sig)
                if ep is None:
                    cur = con.execute(
                        "INSERT INTO fire_episodes (started_ts,centroid_lat,centroid_lng,"
                        "centroid_floor,peak_smoke_ppm,ladders_involved,spread_dir,spread_deg,"
                        "spread_vert,confidence,radius_m,status)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?, 'active')",
                        (int(now), c["lat"], c["lng"], c["floor"], c["smoke"], c["ladders"],
                         c.get("spread") or "-", f.get("bearing_deg", 0.0),
                         c.get("vert") or "-", f["confidence"], c.get("radius_m")))
                    OPEN_EPISODES[sig] = {"id": cur.lastrowid, "lat": c["lat"], "lng": c["lng"]}
                else:
                    con.execute(
                        "UPDATE fire_episodes SET centroid_lat=?, centroid_lng=?,"
                        " centroid_floor=?, peak_smoke_ppm=MAX(peak_smoke_ppm,?),"
                        " ladders_involved=MAX(ladders_involved,?), spread_dir=?,"
                        " spread_deg=?, spread_vert=?, confidence=?, radius_m=?,"
                        " speed_m_min=?, eta_min=? WHERE id=?",
                        (c["lat"], c["lng"], c["floor"], c["smoke"], c["ladders"],
                         c.get("spread") or "-", f.get("bearing_deg", 0.0),
                         c.get("vert") or "-", f["confidence"], c.get("radius_m"),
                         f.get("speed_m_min"), f.get("eta_min"), ep["id"]))
                    ep["lat"], ep["lng"] = c["lat"], c["lng"]
                path = c.get("path") or []
                done = TRACK_WRITTEN.get(sig, 0)
                for p_ in path[done:]:
                    con.execute("INSERT OR IGNORE INTO fire_track (episode_id,ts,lat,lng,"
                                "floor,spread_dir,smoke_ppm) VALUES (?,?,?,?,?,?,?)",
                                (OPEN_EPISODES[sig]["id"], p_["ts"], p_["lat"], p_["lng"],
                                 p_["floor"], p_.get("spread") or "-", p_.get("smoke")))
                TRACK_WRITTEN[sig] = len(path)
            for sig in list(OPEN_EPISODES):
                if sig not in seen:          # that fire is gone
                    con.execute("UPDATE fire_episodes SET status='cleared', ended_ts=?"
                                " WHERE id=?", (int(now), OPEN_EPISODES[sig]["id"]))
                    OPEN_EPISODES.pop(sig, None)
                    TRACK_WRITTEN.pop(sig, None)
        elif not f["active"]:
            for sig, ep in list(OPEN_EPISODES.items()):
                con.execute("UPDATE fire_episodes SET status='cleared', ended_ts=?"
                            " WHERE id=?", (int(now), ep["id"]))
                OPEN_EPISODES.pop(sig, None)
                TRACK_WRITTEN.pop(sig, None)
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

    def _fire_api(self, u, args):
        """GET side of the fire endpoints (history, stored track, tunables)."""
        global CLUSTER_M, CLUSTER_FLOORS, CLEAR_DELAY_S
        if u == "/api/fire/history":
            try:
                n = max(1, min(50, int(args.get("limit", 10))))
            except ValueError:
                n = 10
            con = db_connect(readonly=True)
            try:
                cur = con.execute(
                    "SELECT id, started_ts, ended_ts, centroid_floor, peak_smoke_ppm,"
                    " ladders_involved, spread_dir, spread_vert, radius_m, speed_m_min,"
                    " eta_min, status FROM fire_episodes ORDER BY started_ts DESC LIMIT ?", (n,))
                cols = [c[0] for c in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            finally:
                con.close()
            for r in rows:
                r["duration_s"] = (r["ended_ts"] - r["started_ts"]) if r["ended_ts"] else None
            self._send(200, "application/json", json.dumps({"episodes": rows}))
        elif u == "/api/fire/track":
            try:
                eid = int(args.get("id", 0))
            except ValueError:
                eid = 0
            con = db_connect(readonly=True)
            try:
                cur = con.execute("SELECT ts, lat, lng, floor, spread_dir, smoke_ppm"
                                  " FROM fire_track WHERE episode_id=? ORDER BY ts", (eid,))
                cols = [c[0] for c in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
            finally:
                con.close()
            self._send(200, "application/json", json.dumps({"episode": eid, "points": rows}))
        else:
            if "cluster_m" in args:
                CLUSTER_M = max(5.0, float(args["cluster_m"]))
            if "cluster_floors" in args:
                CLUSTER_FLOORS = max(0, int(args["cluster_floors"]))
            if "clear_delay" in args:
                CLEAR_DELAY_S = max(1.0, float(args["clear_delay"]))
            self._send(200, "application/json", json.dumps({
                "cluster_m": CLUSTER_M, "cluster_floors": CLUSTER_FLOORS,
                "clear_delay_s": CLEAR_DELAY_S,
                "rise_tau_s": RISE_TAU_S, "fall_tau_s": FALL_TAU_S}))

    def do_GET(self):
        u, _, q = self.path.partition("?")
        args = dict(kv.split("=", 1) for kv in q.split("&") if "=" in kv)
        if u == "/api/status":
            total = REAL["wl"] + REAL["wr"]
            diff = abs(REAL["wl"] - REAL["wr"])
            imb = (diff / total * 100.0) if total >= MINACT else 0.0
            e1 = estimate_floor("LADDER-01", FLOOR_SIM.get("LADDER-01", {"pos": REAL_FLOOR})["pos"])
            peers = [dict(id=p["id"], lat=pos_of(p["id"])[0], lng=pos_of(p["id"])[1],
                          floor=estimate_floor(p["id"], FLOOR_SIM.get(p["id"], {"pos": p["floor"]})["pos"])["floor_est"],
                          floor_registry=p["floor"],
                          pressure_pa=estimate_floor(p["id"], FLOOR_SIM.get(p["id"], {"pos": p["floor"]})["pos"])["pressure_pa"],
                          life=LIFE_CACHE.get(p["id"]),
                          alert=(p["alert"] or bool(SIM_ALARM["code"])),
                          hazard=(p["s"] > 200 or p["c"] > 1200),
                          status=peer_status(p), total_g=p["wl"] + p["wr"],
                          tilt_deg=p["tilt"], height_cm=p["h"], smoke=p["s"], co2=p["c"])
                     for p in PEERS.values()]
            alive = (time.time() - LAST_RX) < 5 if LAST_RX else False
            payload = {
                "id": "LADDER-01", "lat": pos_of("LADDER-01")[0], "lng": pos_of("LADDER-01")[1],
                "floor": e1["floor_est"], "floor_registry": REAL_FLOOR,
                "baro": {"pressure_pa": e1["pressure_pa"], "alt_m": e1["alt_m"],
                         "floor_raw": e1["floor_raw"], "src": e1["floor_src"]},
                "weight": {"left_g": REAL["wl"], "right_g": REAL["wr"], "total_g": total,
                           "imb_pct": imb, "unbalance": REAL["w_unbal"],
                           "overload": REAL["overload"]},
                "height": {"tilt_deg": REAL["tilt"], "tilt_unbal": REAL["tilt_unbal"],
                           "cm": REAL["h"], "valid": REAL["h_valid"],
                           "accel_g": REAL["accel"], "fall": REAL["fall"],
                           "roll1_deg": REAL["roll1"], "pitch1_deg": REAL["pitch1"],
                           "roll2_deg": REAL["roll2"], "pitch2_deg": REAL["pitch2"]},
                "alarm": alarm_view(alive),
                "life": LIFE_CACHE.get("LADDER-01"),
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
        elif u in ("/api/fire/history", "/api/fire/track", "/api/fire/config"):
            self._fire_api(u, args)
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
                    for k in ("wl", "wr", "tilt", "h", "s", "c", "floor"):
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
        elif u == "/api/fire/config":
            self._fire_api(u, args)
        elif u == "/api/sim/alarm":
            global SIM_ALARM
            if args.get("clear"):
                SIM_ALARM.update(code=None, since=0.0, acked=False, acked_at=None,
                                 escalated=False)
            elif args.get("ack"):
                SIM_ALARM["acked"] = True
                SIM_ALARM["acked_at"] = int(time.time())
                db_sim_event(SIM_ALARM["code"] or "ACK",
                             acked=1, ack_ts=int(time.time()))
            else:
                code = (args.get("code") or "").upper()
                if code and code not in ALARM_CODES:
                    self._send(400, "application/json",
                               '{"ok":false,"error":"code must be FALL|OVERLOAD|UNBALANCE|TILT"}')
                    return
                if code:
                    SIM_ALARM.update(code=code, since=time.time(), acked=False,
                                     acked_at=None, escalated=False)
                    db_sim_event(code)
                else:
                    SIM_ALARM.update(code=code or None, since=time.time() if code else 0.0)
            self._send(200, "application/json", json.dumps({"ok": True, "alarm": alarm_view(True)}))
        elif u == "/api/pos":
            lid = args.get("id", "")
            if lid != "LADDER-01" and lid not in PEERS:
                self._send(404, "application/json", '{"ok":false,"error":"unknown ladder"}')
                return
            if "lat" in args and "lng" in args:
                POS_SIM[lid] = {"lat": float(args["lat"]), "lng": float(args["lng"])}
            else:
                move_pos(lid, float(args.get("de", 0)), float(args.get("dn", 0)))
            la, ln = pos_of(lid)
            self._send(200, "application/json",
                       json.dumps({"ok": True, "id": lid, "lat": round(la, 6), "lng": round(ln, 6)}))
        elif u == "/api/floor":
            lid = args.get("id", "")
            if lid != "LADDER-01" and lid not in PEERS:
                self._send(404, "application/json", '{"ok":false,"error":"unknown ladder"}')
                return
            cur = FLOOR_SIM.get(lid, {"pos": (REAL_FLOOR if lid == "LADDER-01"
                                              else PEERS[lid]["floor"])})["pos"]
            if "d" in args:
                new = int(round(cur + float(args["d"])))
            else:
                new = int(float(args.get("floor", cur)))
            new = max(1, min(60, new))
            FLOOR_SIM[lid] = dict(pos=new, est=float(new), cand=None, n=0)
            self._send(200, "application/json",
                       json.dumps({"ok": True, "id": lid, "floor": new}))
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
            DB_LAST["event_idx"] = 0
            clear_life_usage("LADDER-01")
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
            "tilt_deg": p["tilt"], "height_cm": p["h"], "floor": p["floor"],
            "gas": {"smoke": p["s"], "co2": p["c"],
                    "aqi": p["s"] * 0.5 + (p["c"] - 400) * 0.1},
            "status": peer_status(p), "alert": p["alert"], "log": p["log"][-16:]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--com", help="serial port, e.g. COM5 (default: auto)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--bind", default="0.0.0.0",
                    help="listen address, e.g. 192.168.4.2 (default 0.0.0.0)")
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

    srv = ThreadingHTTPServer((a.bind, a.port), H)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
