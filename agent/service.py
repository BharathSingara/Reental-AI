"""Durable workflow, integer pricing and auditable human decisions."""
import datetime as dt
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager

from agent.model import extract
from agent.replies import generate_reply


class PastRentalDate(ValueError):
    """The rental starts before the current local business date."""


def pricing(rate, qty, days):
    rental = rate * qty * days
    discount = rental // 10 if days >= 7 else 0
    delivery = 1500 * qty
    subtotal = rental - discount + delivery
    vat = (subtotal * 7 + 50) // 100  # whole-baht half-up rounding
    total = subtotal + vat
    return dict(rate=rate, rental=rental, discount=discount, delivery=delivery,
                subtotal=subtotal, vat=vat, total=total,
                needs_approval=total > 50000 or days > 30)


class Service:
    def __init__(self, db_path, api="http://127.0.0.1:8001", provider="stub",
                 model="gemma4:e2b", ollama_url="http://127.0.0.1:11434", today=None):
        self.db_path, self.api = str(db_path), api
        self.provider, self.model, self.ollama_url = provider, model, ollama_url
        self.today = today or dt.date.today
        self.lock = threading.RLock()
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL,
                    response TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS quotes (
                    id TEXT PRIMARY KEY, event_id TEXT UNIQUE NOT NULL,
                    conversation_id TEXT NOT NULL, details TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, action TEXT NOT NULL, reference TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS drafts (
                    conversation_id TEXT PRIMARY KEY, details TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS customer_messages (
                    quote_id TEXT NOT NULL, status TEXT NOT NULL, response TEXT NOT NULL,
                    PRIMARY KEY(quote_id, status));
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=120)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def api_get(self, path):
        for attempt in range(3):
            try:
                with urllib.request.urlopen(self.api + path, timeout=2) as response:
                    return json.load(response)
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(0.1 * (attempt + 1))

    @staticmethod
    def log(db, action, reference):
        # No sender details or chat content in audit / application logs.
        db.execute("INSERT INTO audit(action, reference) VALUES (?, ?)", (action, reference))

    def compose(self, db, result, reference, language="English"):
        if self.provider == "ollama":
            result = generate_reply(result, self.model, self.ollama_url, language)
            self.log(db, "reply_generated" if result["reply_source"] == "ollama" else "reply_fallback", reference)
        else:
            result = {**result, "reply_source": "template"}
        if result.get("quote_id"):
            # Persist once, so duplicate events and status polling never regenerate.
            public_message = {k: result[k] for k in ("reply", "reply_source", "reply_model") if k in result}
            db.execute("INSERT OR REPLACE INTO customer_messages VALUES (?,?,?)",
                       (result["quote_id"], result["status"], json.dumps(public_message)))
        return result

    def handle(self, event):
        if not isinstance(event, dict):
            raise ValueError("Expected an event object")
        for key in ("event_id", "conversation_id", "text"):
            if not isinstance(event.get(key), str) or not event[key].strip() or len(event[key]) > (4000 if key == "text" else 128):
                raise ValueError("Provide valid event_id, conversation_id and text")
        eid, cid = event["event_id"], event["conversation_id"]
        language = "Thai" if re.search(r"[\u0e00-\u0e7f]", event["text"]) else "English"
        with self.lock, self.connect() as db:
            # Lock across lookup and commit, including across server processes.
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT response, conversation_id FROM events WHERE event_id=?", (eid,)).fetchone()
            if old:
                if old["conversation_id"] != cid:
                    raise ValueError("Event belongs to another conversation")
                self.log(db, "duplicate_ignored", eid)
                return json.loads(old["response"])
            self.log(db, "request_received", eid)
            try:
                parsed = extract(event["text"], self.provider, self.model, self.ollama_url)
                previous = db.execute("SELECT details FROM drafts WHERE conversation_id=?", (cid,)).fetchone()
                if previous:
                    from agent.model import validate
                    saved = json.loads(previous["details"])
                    if not parsed["qty_explicit"]:
                        parsed["qty"] = saved.get("qty", 1)
                    for key in ("type", "start", "days"):
                        if not parsed.get(key):
                            parsed[key] = saved.get(key)
                    parsed = validate(parsed)
                if parsed.get("start") and dt.date.fromisoformat(parsed["start"]) < self.today():
                    # Retain useful equipment/quantity details, but ask for a new start.
                    corrected = dict(parsed, start=None, end=None)
                    db.execute("INSERT OR REPLACE INTO drafts VALUES (?, ?)", (cid, json.dumps(corrected)))
                    raise PastRentalDate()
                if parsed["missing"]:
                    db.execute("INSERT OR REPLACE INTO drafts VALUES (?, ?)", (cid, json.dumps(parsed)))
                    labels = {"type": "equipment type", "start": "start date (YYYY-MM-DD)", "days": "number of days"}
                    result = {"status": "needs_details", "reply": "Please provide the " + ", ".join(labels[k] for k in parsed["missing"]) + "."}
                    self.log(db, "details_requested", eid)
                else:
                    db.execute("DELETE FROM drafts WHERE conversation_id=?", (cid,))
                    query = urllib.parse.urlencode({"type": parsed["type"], "from": parsed["start"], "to": parsed["end"]})
                    availability = self.api_get("/availability?" + query)
                    self.log(db, "availability_checked", eid)
                    if availability["count"] < parsed["qty"]:
                        result = {"status": "unavailable", "reply": f"Only {availability['count']} {parsed['type']}(s) are available for those dates. Please try another quantity or date range."}
                        self.log(db, "insufficient_availability", eid)
                    else:
                        rates = self.api_get("/rates")
                        rate = int(next(r["day_rate_thb"] for r in rates if r["type"] == parsed["type"]))
                        if rate <= 0:
                            raise ValueError("Invalid rate")
                        q = dict(parsed, **pricing(rate, parsed["qty"], parsed["days"]))
                        q.pop("missing", None)
                        q.pop("qty_explicit", None)
                        q["valid_until"] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7)).isoformat()
                        q["response_language"] = language
                        q["id"] = "Q-" + uuid.uuid4().hex[:10].upper()
                        q["status"] = "pending" if q["needs_approval"] else "sent"
                        db.execute("INSERT INTO quotes(id,event_id,conversation_id,details,status) VALUES (?,?,?,?,?)",
                                   (q["id"], eid, cid, json.dumps(q), q["status"]))
                        self.log(db, "quote_drafted", q["id"])
                        self.log(db, "approval_requested" if q["needs_approval"] else "quote_sent", q["id"])
                        if q["needs_approval"]:
                            result = {"status": "pending", "reply": "Your request has been sent to our team for approval. Your quotation will appear here after approval.", "quote_id": q["id"]}
                        else:
                            result = {"status": "sent", "reply": f"Your quotation is ready: ฿{q['total']:,}, including VAT. Valid for 7 days. This quotation does not reserve equipment.", "quote": q, "quote_id": q["id"]}
            except PastRentalDate:
                result = {"status": "invalid_request", "reason": "past_date",
                          "reply": f"The rental start date is in the past. Please choose {self.today().isoformat()} or a later date. No quotation has been issued."}
                self.log(db, "past_date_rejected", eid)
            except ValueError:
                result = {"status": "invalid_request", "reply": "Please check your equipment, quantity and dates. Use a positive quantity and duration, with dates in YYYY-MM-DD format."}
                self.log(db, "validation_failed", eid)
            except (OSError, KeyError, TypeError, StopIteration):
                result = {"status": "service_unavailable", "reply": "We cannot verify your request right now. No quotation has been issued. Please try again shortly."}
                self.log(db, "dependency_failed", eid)
            result = self.compose(db, result, eid, language)
            db.execute("INSERT INTO events(event_id,conversation_id,response) VALUES (?,?,?)", (eid, cid, json.dumps(result)))
            return result

    def dashboard(self):
        with self.connect() as db:
            quotes = [dict(json.loads(r["details"]), status=r["status"], created_at=r["created_at"])
                      for r in db.execute("SELECT * FROM quotes ORDER BY rowid DESC")]
            audit = [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 60")]
            count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        return {"quotes": quotes, "audit": audit, "requests": count,
                "provider": self.provider, "model": self.model if self.provider == "ollama" else "Deterministic stub"}

    def customer_quotes(self, cid):
        with self.connect() as db:
            result = []
            for r in db.execute("SELECT * FROM quotes WHERE conversation_id=?", (cid,)):
                # Pending/rejected amounts and quote details stay staff-only.
                q = {"id": r["id"], "status": r["status"]}
                if r["status"] == "sent":
                    q.update(json.loads(r["details"]))
                    q["status"] = "sent"
                message = db.execute("SELECT response FROM customer_messages WHERE quote_id=? AND status=?",
                                     (r["id"], r["status"])).fetchone()
                if message:
                    q.update(json.loads(message["response"]))
                result.append(q)
            return result

    def decide(self, quote_id, decision):
        if decision not in ("approve", "reject"):
            raise ValueError("Choose approve or reject")
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM quotes WHERE id=?", (quote_id,)).fetchone()
            if not row:
                raise ValueError("Quote not found")
            if row["status"] != "pending":
                raise ValueError("Quote has already been reviewed")
            details = json.loads(row["details"])
            if decision == "approve" and dt.date.fromisoformat(details["start"]) < self.today():
                raise ValueError("Rental start date is in the past; request a new quotation")
            if dt.datetime.fromisoformat(details["valid_until"]) < dt.datetime.now(dt.timezone.utc):
                raise ValueError("Quote expired; request a new quotation")
            status = "sent" if decision == "approve" else "rejected"
            db.execute("UPDATE quotes SET status=? WHERE id=?", (status, quote_id))
            self.log(db, "staff_approved" if decision == "approve" else "staff_rejected", quote_id)
            if decision == "approve":
                self.log(db, "quote_sent", quote_id)
                public = {"status": status, "quote_id": quote_id,
                          "reply": f"Your quotation is ready: ฿{details['total']:,}, including VAT. Valid until {details['valid_until'][:10]}. This quotation does not reserve equipment."}
            else:
                public = {"status": status, "quote_id": quote_id,
                          "reply": "Our team could not approve your request. Please contact the rental team or try different rental details."}
            self.compose(db, public, quote_id, details.get("response_language", "English"))
            return {"status": status}
