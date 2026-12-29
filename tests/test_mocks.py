"""Sanity tests for the provided mocks only (not for your agent).
Run from the repo root: python3 -m unittest discover -s tests -v
"""
import json
import os
import sys
import threading
import unittest
import urllib.request
from http.server import HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mock"))
import business_api as b  # noqa: E402
import stub_model as sm  # noqa: E402


class T(unittest.TestCase):
    def test_fleet_size(self):
        self.assertEqual(len(b.rows("machines.csv")), 80)

    def test_stub_dates_inclusive(self):
        e = sm.extract("ขอเช่ารถขุด 1 คัน เริ่ม 2026-12-10 3 วัน")
        self.assertEqual((e["days"], e["end"]), (3, "2026-12-12"))
        e = sm.extract("รถขุด 1 คัน เริ่ม 2026-12-10 ถึง 2027-01-13")
        self.assertEqual(e["days"], 35)

    def test_incomplete_message(self):
        self.assertEqual(sm.extract("อยากเช่ารถเครนค่ะ")["missing"], ["start", "days"])

    def test_scenario_availability_matches_data(self):
        for s in json.load(open(os.path.join(ROOT, "data", "scenarios.json"), encoding="utf-8")):
            e = sm.extract(s["text"])
            if s["expect"]["available_count"] is not None:
                self.assertEqual(len(b.available(e["type"], e["start"], e["end"])),
                                 s["expect"]["available_count"], s["scenario"])

    def test_http_and_chaos(self):
        srv = HTTPServer(("127.0.0.1", 0), b.H)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            u = f"http://127.0.0.1:{port}/availability?type=crane&from=2026-12-21&to=2026-12-22"
            self.assertEqual(json.load(urllib.request.urlopen(u))["count"], 0)
            req = urllib.request.Request(f"http://127.0.0.1:{port}/_chaos", b'{"mode":"down"}')
            urllib.request.urlopen(req)
            with self.assertRaises(urllib.error.HTTPError) as c:
                urllib.request.urlopen(u)
            self.assertEqual(c.exception.code, 503)
        finally:
            b.STATE["down"] = False
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
