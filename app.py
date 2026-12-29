"""Run the local demo: python app.py (Python standard library only)."""
import argparse
import datetime as dt
import hmac
import json
import os
from pathlib import Path
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from agent.service import Service

ROOT = Path(__file__).resolve().parent


def make_server(service, token, port=8080):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def staff(self):
            return hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + token)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/api/config":
                return self.send_json(200, {"provider": service.provider, "model": service.model if service.provider == "ollama" else "Deterministic stub", "today": service.today().isoformat()})
            if url.path == "/api/dashboard":
                if not self.staff():
                    return self.send_json(401, {"error": "Enter the staff token shown in the server terminal."})
                return self.send_json(200, service.dashboard())
            if url.path == "/api/quotes":
                cid = parse_qs(url.query).get("conversation_id", [""])[0]
                return self.send_json(200, {"quotes": service.customer_quotes(cid)})
            files = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
            if url.path not in files:
                return self.send_json(404, {"error": "Not found"})
            name = files[url.path]
            body = (ROOT / "web" / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8"}[name.rsplit(".", 1)[1]])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            origin = self.headers.get("Origin")
            if origin and origin not in (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
                return self.send_json(403, {"error": "Origin not allowed"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    return self.send_json(413, {"error": "Request body must be between 1 and 16384 bytes"})
                if self.headers.get_content_type() != "application/json":
                    return self.send_json(415, {"error": "Use application/json"})
                body = json.loads(self.rfile.read(size))
                if self.path == "/webhook":
                    return self.send_json(200, service.handle(body))
                if self.path == "/api/decision":
                    if not self.staff():
                        return self.send_json(401, {"error": "Staff token required"})
                    if not isinstance(body, dict):
                        raise ValueError("Expected an object")
                    return self.send_json(200, service.decide(body.get("quote_id"), body.get("decision")))
                self.send_json(404, {"error": "Not found"})
            except (ValueError, TypeError, UnicodeError) as error:
                self.send_json(400, {"error": str(error) if not isinstance(error, json.JSONDecodeError) else "Invalid JSON"})
            except Exception:
                self.send_json(500, {"error": "Unexpected error; please retry"})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default=str(ROOT / "rentline.sqlite3"))
    parser.add_argument("--api", default="http://127.0.0.1:8001")
    parser.add_argument("--provider", choices=("stub", "ollama"), default=os.getenv("MODEL_PROVIDER", "stub"))
    parser.add_argument("--model", default=os.getenv("OLLAMA_MODEL", "gemma4:e2b"))
    parser.add_argument("--today", default=os.getenv("RENTLINE_TODAY"),
                        help="Optional YYYY-MM-DD business date override for scenario replay")
    args = parser.parse_args()
    today_override = dt.date.fromisoformat(args.today) if args.today else None
    today_fn = (lambda d=today_override: (lambda: d))() if today_override else None
    token = os.getenv("STAFF_TOKEN") or secrets.token_urlsafe(24)
    service = Service(args.db, args.api, args.provider, args.model, today=today_fn)
    server = make_server(service, token, args.port)
    print(f"Rentline: http://127.0.0.1:{args.port}", flush=True)
    print(f"Staff token: {token}", flush=True)
    if today_override:
        print(f"Business date override: {today_override.isoformat()}", flush=True)
    print(f"Model provider: {args.provider} | Ctrl+C to stop", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
