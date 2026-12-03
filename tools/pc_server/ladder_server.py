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
import argparse, json, math, re, sys, threading, time, webbrowser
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
    <span class="fake" style="margin-left:auto;">web v2 &middot; 03-Dec-2024</span>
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
    <span class="fake" style="margin-left:auto;">web v2 &middot; 03-Dec-2024</span>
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
            self._send(200, "application/json", json.dumps({
                "id": "LADDER-01", "lat": 22.4196, "lng": 114.2068,
                "weight": {"left_g": REAL["wl"], "right_g": REAL["wr"], "total_g": total,
                           "imb_pct": imb, "unbalance": REAL["w_unbal"],
                           "overload": REAL["overload"]},
                "height": {"tilt_deg": REAL["tilt"], "tilt_unbal": REAL["tilt_unbal"],
                           "cm": REAL["h"], "valid": REAL["h_valid"],
                           "accel_g": REAL["accel"], "fall": REAL["fall"]},
                "alarm": {"code": REAL["code"] if alive else "NO SERIAL",
                          "active": REAL["code"] != "OK", "acked": False, "escalated": False},
                "fire": {"active": False, "lat": 0.0, "lng": 0.0, "spread": "None"},
                "peers": peers}))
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

    print("=" * 58)
    print("  Smart Ladder - PC bridge")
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
