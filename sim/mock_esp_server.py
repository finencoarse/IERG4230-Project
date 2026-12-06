#!/usr/bin/env python3
"""Mock of the ESP8266 web server, for checking the dashboard in a real browser.

It serves the *actual* dashboard from LadderWeb.cpp (the PROGMEM
raw literal) and answers every endpoint with the exact JSON shape that
LadderWeb::handleApiStatus() / peerJson() / handleApiLog() build.

    python sim/mock_esp_server.py --port 8791 [--link-down]
"""
import argparse, json, os, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "LadderWeb.cpp")

def load_dashboard():
    src = open(SRC, encoding="utf-8").read()
    i = src.index('R"rawliteral(') + len('R"rawliteral(')
    j = src.index(')rawliteral"', i)
    return src[i:j]

DASH = load_dashboard()
LINK_OK = True

def status():
    return {
        "id": "LADDER-01", "lat": 22.4196, "lng": 114.2068,
        "weight": {"left_g": 812.0, "right_g": 188.0, "total_g": 1000.0,
                   "imb_pct": 62.4, "unbalance": True, "overload": False},
        "height": {"tilt_deg": -9.3, "tilt_unbal": True, "cm": 143.0,
                   "valid": True, "accel_g": 1.13, "fall": False},
        "alarm": {"code": "WT UNBALANCE", "active": True, "acked": False,
                  "escalated": False},
        "fire": {"active": False, "lat": 0.0, "lng": 0.0, "spread": "None"},
        "link": {"ok": LINK_OK, "seq": 1234},
        "peers": [
            {"id": "LADDER-02", "lat": 22.4201, "lng": 114.2076, "alert": False,
             "status": "OK", "total_g": 238.0, "tilt_deg": 2.0,
             "height_cm": 180.0, "smoke": 15, "co2": 430},
            {"id": "LADDER-03", "lat": 22.4191, "lng": 114.2082, "alert": True,
             "status": "GAS HAZARD", "total_g": 185.0, "tilt_deg": 1.0,
             "height_cm": 150.0, "smoke": 240, "co2": 900},
        ],
    }

def log_json(n=20):
    events = [
        {"ts": 1764940000, "up": 1500, "c": "OK", "w": 1000, "tilt": -9, "h": 143,
         "fall": 0, "esc": 0, "ack": 0},
        {"ts": 1764940030, "up": 31500, "c": "TILT UNBALANCE", "w": 1000, "tilt": -9,
         "h": 143, "fall": 0, "esc": 0, "ack": 0},
        {"ts": 0, "up": 92500, "c": "WT UNBALANCE", "w": 1000, "tilt": -9, "h": 143,
         "fall": 0, "esc": 1, "ack": 0},
    ]
    return {"count": len(events), "events": events[-n:]}

def peer(idx):
    table = {
        "LADDER-02": {"id": "LADDER-02", "lat": 22.4201, "lng": 114.2076,
                      "wl": 120.0, "wr": 118.0, "tilt": 2.0, "h": 180.0,
                      "s": 15.0, "c": 430.0, "status": "OK", "alert": False},
        "LADDER-03": {"id": "LADDER-03", "lat": 22.4191, "lng": 114.2082,
                      "wl": 90.0, "wr": 95.0, "tilt": 1.0, "h": 150.0,
                      "s": 240.0, "c": 900.0, "status": "GAS HAZARD", "alert": True},
    }
    p = table[idx]
    total = p["wl"] + p["wr"]
    diff = abs(p["wl"] - p["wr"])
    return {
        "id": p["id"], "lat": p["lat"], "lng": p["lng"],
        "weight": {"left_g": p["wl"], "right_g": p["wr"], "total_g": total,
                   "imb_pct": (diff / total * 100.0) if total >= 50 else 0.0},
        "tilt_deg": p["tilt"], "height_cm": p["h"],
        "gas": {"smoke": p["s"], "co2": p["c"],
                "aqi": p["s"] * 0.5 + (p["c"] - 400.0) * 0.1},
        "status": p["status"], "alert": p["alert"],
        "log": [{"up": 1200, "c": "OK"}, {"up": 60000, "c": p["status"]}],
    }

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
        if u == "/":
            self._send(200, "text/html", DASH)
        elif u == "/api/status":
            self._send(200, "application/json", json.dumps(status()))
        elif u == "/api/log":
            self._send(200, "application/json", json.dumps(log_json(int(args.get("n", 20)))))
        elif u == "/api/peer":
            pid = args.get("id", "")
            if pid in ("LADDER-02", "LADDER-03"):
                self._send(200, "application/json", json.dumps(peer(pid)))
            else:
                self._send(404, "application/json", '{"ok":false,"err":"unknown ladder id"}')
        else:
            self._send(404, "text/plain", "not found")
    def do_POST(self):
        u, _, _q = self.path.partition("?")
        if u.startswith("/api/ack") or u.startswith("/api/tare"):
            body = '{"ok":true}'
        elif u == "/api/peer":
            body = json.dumps(peer("LADDER-02"))
        else:
            body = '{"ok":true}'
        self._send(200, "application/json", body)
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--link-down", action="store_true")
    a = ap.parse_args()
    LINK_OK = not a.link_down
    print("mock ESP web server on http://127.0.0.1:%d  (link %s)"
          % (a.port, "UP" if LINK_OK else "DOWN"), flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
