"""Stub model: a deterministic stand-in for an LLM (no network). Import it or call it from your agent.

extract(text) -> {"type","qty","start","end","days","confidence","missing"}
  Understands: รถขุด/excavator, รถเครน/crane, รถยก/forklift · "N คัน" · "เริ่ม YYYY-MM-DD" · "N วัน" or "ถึง YYYY-MM-DD".
  Dates are inclusive: start 2026-12-10 + 3 วัน = ends 2026-12-12.
  confidence is 1.0 when type, start and (days or end) are all found, else lower; `missing` lists what to ask.
You may replace this with a free or local model, but keep the same output shape if you want to reuse the scenarios.
"""
import datetime as dt
import re

TYPES = {"excavator": ("รถขุด", "excavator"), "crane": ("รถเครน", "crane"), "forklift": ("รถยก", "forklift")}


def extract(text):
    t = text.lower()
    out = {"type": None, "qty": 1, "start": None, "end": None, "days": None, "missing": []}
    for k, words in TYPES.items():
        if any(w in t for w in words):
            out["type"] = k
    m = re.search(r"(\d+)\s*คัน", t)
    if m:
        out["qty"] = int(m.group(1))
    m = re.search(r"เริ่ม\s*(\d{4}-\d{2}-\d{2})", t)
    if m:
        out["start"] = m.group(1)
    m = re.search(r"(\d+)\s*วัน", t)
    if m:
        out["days"] = int(m.group(1))
    m = re.search(r"ถึง\s*(\d{4}-\d{2}-\d{2})", t)
    if m:
        out["end"] = m.group(1)
    if out["start"]:
        s = dt.date.fromisoformat(out["start"])
        if out["end"] and not out["days"]:
            out["days"] = (dt.date.fromisoformat(out["end"]) - s).days + 1
        elif out["days"] and not out["end"]:
            out["end"] = (s + dt.timedelta(days=out["days"] - 1)).isoformat()
    for k in ("type", "start", "days"):
        if not out[k]:
            out["missing"].append(k)
    out["confidence"] = 1.0 if not out["missing"] else round(1 - 0.3 * len(out["missing"]), 1)
    return out
