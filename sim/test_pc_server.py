#!/usr/bin/env python3
"""Run tools/pc_server/ladder_server.py against simulated Nano serial lines.

No COM port, no pyserial, no browser: we import the module, feed it the exact
lines SmartLadder.ino prints on the AVR build, then query its HTTP API.

    python sim/test_pc_server.py
"""
import importlib.util
import json
import os
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "..", "tools", "pc_server", "ladder_server.py")

spec = importlib.util.spec_from_file_location("ladder_server", SERVER)
ls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ls)

fails = []


def check(cond, msg):
    if cond:
        print("  ok   ", msg)
    else:
        print("  FAIL ", msg)
        fails.append(msg)


def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8799" + path, timeout=5) as r:
        return json.loads(r.read().decode())


def main():
    print("== 1. serial parsing ==")
    line_ok = "L:12.3g R:45.6g Tilt:1.8d H:286.4cm |a|:1.01g Alm:OK link:0"
    line_no_echo = "L:12.3g R:45.6g Tilt:1.8d H:--cm |a|:1.01g Alm:OK link:2"
    line_unbal = "L:800.0g R:200.0g Tilt:2.0d H:150.0cm |a|:1.00g Alm:WT UNBALANCE link:0"
    line_tilt = "L:100.0g R:100.0g Tilt:12.5d H:150.0cm |a|:1.00g Alm:TILT UNBALANCE link:0"
    line_fall = "L:100.0g R:100.0g Tilt:2.0d H:150.0cm |a|:0.20g Alm:FALL DETECTED link:0"

    check(ls.apply_line(line_ok), "parses a normal telemetry line")
    check(abs(ls.REAL["wl"] - 12.3) < 1e-6 and abs(ls.REAL["wr"] - 45.6) < 1e-6, "weights parsed")
    check(ls.apply_line(line_no_echo) and ls.REAL["h_valid"] is False, "'--' -> height invalid")
    check(not ls.apply_line("garbage that is not telemetry"), "garbage rejected")

    check(ls.apply_line(line_unbal) and ls.REAL["code"] == "WT UNBALANCE", "unbalance code")
    check(ls.apply_line(line_tilt) and ls.REAL["code"] == "TILT UNBALANCE", "tilt code")
    check(ls.apply_line(line_fall) and ls.REAL["fall"] is True, "fall flag")
    # The first two lines are both "OK", so only the three real changes are logged.
    check(len(ls.REAL_LOG) == 3, "one log entry per code change, not per line (%d)" % len(ls.REAL_LOG))
    check([e["c"] for e in ls.REAL_LOG] == ["WT UNBALANCE", "TILT UNBALANCE", "FALL DETECTED"],
          "log holds exactly the three transitions")

    print("== 2. http api ==")
    srv = ls.ThreadingHTTPServer(("127.0.0.1", 8799), ls.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.4)

    st = get("/api/status")
    check(st["id"] == "LADDER-01", "status id")
    check(st["alarm"]["code"] == "FALL DETECTED", "alarm code survives to the api")
    check(st["height"]["fall"] is True, "fall exposed")
    check(len(st["peers"]) == 2, "two simulated peers")
    check(abs(st["weight"]["total_g"] - 200.0) < 1e-6, "total weight = left+right")

    lg = get("/api/log?n=10")
    check(lg["count"] == 3 and isinstance(lg["events"], list), "event log endpoint")
    check(lg["events"][-1]["c"] == "FALL DETECTED", "newest event is the fall")

    peer = get("/api/peer?id=LADDER-02")
    check(peer["id"] == "LADDER-02" and "log" in peer, "peer detail + ram log")

    print("== 3. dashboard html ==")
    with urllib.request.urlopen("http://127.0.0.1:8799/", timeout=5) as r:
        html = r.read().decode()
    check("<title>Smart Ladder Fleet</title>" in html, "index serves the dashboard")
    check("loadFleet" in html and "openDetail" in html, "dashboard script present")

    srv.shutdown()
    print()
    print("RESULT:", "PASS" if not fails else "%d FAILURES" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
