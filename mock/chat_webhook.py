"""Mock chat platform: sends scripted customer messages to YOUR agent's webhook (stdlib only).

Your agent must listen on http://127.0.0.1:8080/webhook (change with --target) and answer
HTTP 200 with JSON {"reply": "<text to send back to the customer>"}.

Usage:
  python3 mock/chat_webhook.py --list
  python3 mock/chat_webhook.py S1 S3          # send these scenarios in order
  python3 mock/chat_webhook.py --all          # S1..S9 (S7 re-sends S1's event_id on purpose)
  python3 mock/chat_webhook.py S1 --twice     # send the same event twice, like a platform retry
Payload: {"event_id","conversation_id","sender":{"name","phone"},"text","ts"}
Each call prints the reply and what the scenario expects (data/scenarios.json).
"""
import argparse
import json
import os
import time
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def post(target, payload):
    req = urllib.request.Request(target, json.dumps(payload).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status, json.loads(r.read() or b"{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--twice", action="store_true")
    ap.add_argument("--target", default="http://127.0.0.1:8080/webhook")
    a = ap.parse_args()
    sc = json.load(open(os.path.join(BASE, "data", "scenarios.json"), encoding="utf-8"))
    if a.list:
        for s in sc:
            print(s["scenario"], s["event_id"], s["text"], "->", s["expect"]["note"])
        return
    chosen = sc if a.all else [s for s in sc if s["scenario"] in a.ids]
    for s in chosen:
        payload = {k: s[k] for k in ("event_id", "conversation_id", "sender", "text")}
        payload["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        for _ in range(2 if a.twice else 1):
            code, body = post(a.target, payload)
            print(f"[{s['scenario']}] {code} reply={body.get('reply')!r}")
        print("   expect:", json.dumps(s["expect"], ensure_ascii=False))


if __name__ == "__main__":
    main()
