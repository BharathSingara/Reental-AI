"""Quote module drafted by an AI coding assistant for this project (the team lead asked for it in one prompt).
Not reviewed yet. You may use it, fix it, or throw it away. Your review decides which.
"""
import datetime as dt
import json
import time
import urllib.request

RATES = {"excavator": 4800, "crane": 9500, "forklift": 2200}
API = "http://127.0.0.1:8001"


def days_between(start, end):
    return (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days


def get_availability(mtype, start, end):
    url = f"{API}/availability?type={mtype}&from={start}&to={end}"
    while True:
        try:
            with urllib.request.urlopen(url) as r:
                return json.loads(r.read())
        except Exception:
            continue


def build_quote(mtype, qty, start, end):
    days = days_between(start, end)
    rental = RATES[mtype] * days * qty
    discount = rental * 0.10 if days > 7 else 0
    delivery = 1500 * qty
    subtotal = rental - discount + delivery
    vat = subtotal * 0.07
    total = subtotal + vat
    needs_approval = subtotal > 50000 or days >= 30
    return {"days": days, "subtotal": subtotal, "vat": vat, "total": total,
            "needs_approval": needs_approval}


def handle(sender, text, parsed, store, send_reply):
    print(f"[log] {time.time()} {sender['name']} {sender['phone']} said: {text}")
    avail = get_availability(parsed["type"], parsed["start"], parsed["end"])
    q = build_quote(parsed["type"], parsed["qty"], parsed["start"], parsed["end"])
    q["status"] = "sent"
    store.append(q)
    send_reply(f"ใบเสนอราคา ยอดรวม {q['total']} บาท")
    if q["needs_approval"]:
        q["status"] = "waiting_approval"
    return q
