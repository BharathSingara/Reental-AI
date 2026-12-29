"""Mock business API for the equipment-rental company (fictional). stdlib only, no network beyond localhost.

Run:  python3 mock/business_api.py [--port 8001] [--fail-first N]
  GET  /machines[?type=excavator]
  GET  /rates
  GET  /availability?type=excavator&from=2026-12-10&to=2026-12-12   (dates inclusive)
  POST /_chaos   {"mode": "down" | "ok"}     (down = every request returns 503)
--fail-first N: the first N requests return 503, then recover (to test retry).
A machine is unavailable when a booking with status confirmed or hold overlaps the dates.
"""
import argparse
import csv
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
STATE = {"down": False, "fail_first": 0, "seen": 0}


def rows(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def available(mtype, start, end):
    busy = {b["machine_id"] for b in rows("bookings.csv")
            if b["status"] in ("confirmed", "hold") and not (end < b["start"] or start > b["end"])}
    return [m for m in rows("machines.csv") if m["type"] == mtype and m["machine_id"] not in busy]


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _chaos(self):
        STATE["seen"] += 1
        if STATE["down"] or STATE["seen"] <= STATE["fail_first"]:
            self._send(503, {"error": "service unavailable"})
            return True
        return False

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if self._chaos():
            return
        if u.path == "/machines":
            ms = rows("machines.csv")
            if "type" in q:
                ms = [m for m in ms if m["type"] == q["type"]]
            return self._send(200, ms)
        if u.path == "/rates":
            return self._send(200, rows("rates.csv"))
        if u.path == "/availability":
            if not all(k in q for k in ("type", "from", "to")) or q["to"] < q["from"]:
                return self._send(400, {"error": "need type, from, to (YYYY-MM-DD, to >= from)"})
            ids = [m["machine_id"] for m in available(q["type"], q["from"], q["to"])]
            return self._send(200, {"type": q["type"], "from": q["from"], "to": q["to"],
                                    "count": len(ids), "machine_ids": ids})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path == "/_chaos":
            n = int(self.headers.get("Content-Length", 0))
            mode = json.loads(self.rfile.read(n) or b"{}").get("mode")
            STATE["down"] = mode == "down"
            return self._send(200, {"down": STATE["down"]})
        self._send(404, {"error": "not found"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--fail-first", type=int, default=0)
    a = ap.parse_args()
    STATE["fail_first"] = a.fail_first
    HTTPServer(("127.0.0.1", a.port), H).serve_forever()
