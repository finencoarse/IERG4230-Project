#!/usr/bin/env python3
"""Serve the REAL PC-bridge dashboard (tools/pc_server/ladder_server.py) with a
simulated Nano feed, so the page can be opened in a browser.

    python sim/serve_demo.py --port 8792
"""
import argparse, importlib.util, os, sys, threading, time
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "..", "tools", "pc_server", "ladder_server.py")

spec = importlib.util.spec_from_file_location("ladder_server", SERVER)
ls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ls)

LINES = [
    "L:812.0g R:188.0g Tilt:-9.3d H:143.0cm |a|:1.13g Alm:WT UNBALANCE link:0",
]

def feed():
    # one code change so the event log has something in it
    ls.apply_line("L:500.0g R:500.0g Tilt:0.5d H:150.0cm |a|:1.00g Alm:OK link:0")
    time.sleep(0.2)
    for ln in LINES:
        ls.apply_line(ln)
        time.sleep(0.2)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8792)
    a = ap.parse_args()
    feed()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), ls.H)
    print("PC bridge dashboard: http://127.0.0.1:%d/" % a.port, flush=True)
    srv.serve_forever()
