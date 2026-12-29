# Elective A: Tech-Lead Note

## 1. Code Review of `ai_draft/quote.py`

`ai_draft/quote.py` is **not safe for production** and is unused at runtime. It has 10 defects:

| Severity | Location | Defect |
|---|---|---|
| **Critical** | `handle()` L44–48 | Sets `status = "sent"` and calls `send_reply()` with `q['total']` **before** checking `q["needs_approval"]` — leaks unapproved high-value quotes. |
| **Critical** | `handle()` L42–43 | Fetches `avail` from `get_availability()` and ignores it; quotes even when `0` units are available (fails S5/S8). |
| **Critical** | `get_availability()` L17–24 | Infinite `while True` retry loop with no timeout, backoff, or retry cap; hangs indefinitely and floods the API during outages. |
| **Critical** | `handle()` L41 | `print(f"[log] ... {sender['name']} {sender['phone']} said: {text}")` logs customer PII and raw messages to stdout. |
| **High** | `days_between()` L13–14 | Uses `(end - start).days` instead of inclusive `+ 1` (underbills by 1 day, e.g. `12-10` to `12-12` = 2 instead of 3). |
| **High** | `build_quote()` L30, L33 | Discount triggers at `days > 7` instead of `days >= 7` (7-day rentals miss 10% off); discount and VAT use float math instead of integer rounding. |
| **High** | `build_quote()` L35 | Approval checks `subtotal > 50000 or days >= 30` instead of `total > 50000 or days > 30` (fails S3; wrongly flags exact 30-day rentals). |
| **Medium** | `RATES` L9 | Hardcodes daily rates instead of calling `GET /rates`. |
| **Medium** | `handle()` L45 | In-memory `store` list only; no SQLite persistence and no `event_id` deduplication (retries double-quote). |
| **Medium** | `build_quote()` / `handle()` | No validation for missing fields, `qty <= 0`, `end < start`, past dates, 7-day `valid_until`, or prompt injection. |

---

## 2. Prioritized Fix Tickets (5 Tickets)

1. **TICKET-1 (P0 — Pre-Approval Privacy & Outage Safety):** Gate quoting on `avail["count"] >= qty`, suppress price/quote output whenever `needs_approval` is true, and bound API HTTP calls (2s timeout, max 3 attempts) to return a safe `"cannot verify right now"` reply on failure.
2. **TICKET-2 (P0 — PII Redaction & Durable Idempotency):** Remove `sender` name/phone and raw chat text from all logs/DB records; store `events` (keyed by `event_id`), `quotes`, and `audit` atomically in SQLite so retries and restarts never duplicate quotes.
3. **TICKET-3 (P1 — Pricing, Inclusive Dates & Thresholds):** Fetch `/rates` from API; compute `days = (end - start).days + 1`; apply 10% floor discount for `days >= 7`; round VAT to whole baht; set `needs_approval = (total > 50000 or days > 30)` and 7-day `valid_until`.
4. **TICKET-4 (P1 — Input Validation & Injection Isolation):** Reject past/invalid dates before calling the API, store partial `drafts` to ask for missing fields, and prevent untrusted message text from altering pricing or approval flags.
5. **TICKET-5 (P2 — Staff Review & Concurrency):** Add token-protected staff approval/rejection endpoints that recheck start date and expiry before releasing quotes, and move external HTTP/LLM calls outside long-held DB write locks.

---

## 3. Reply to Khun Chan — Questions 1 & 2

> **1. Should the agent auto-approve up to 150,000 THB?**  
> **Recommendation:** **Keep the 50,000 THB limit at launch**, and consider raising it gradually to **75,000–100,000 THB** only after 2–4 weeks of clean live audits. Do **not** jump to 150,000 THB now.  
> **Risks:** Raising the cap 3× triples our exposure if a customer message is misread; 100k–150k THB jobs (typically cranes or multi-machine orders) often require transport feasibility, operator scheduling, and credit checks the bot cannot verify; and because quotes do not lock machines, auto-issuing large quotes risks over-promising during busy weeks. To cut wait times safely, add a **15-minute staff alert** for pending quotes.
>
> **2. When the availability system is down, can we say "available" and check later?**  
> **Recommendation:** **No — never claim equipment is available without checking.**  
> **Risks:** Our booking data already shows 100% booked periods (e.g., cranes on Dec 21–22). Promising availability when zero units are free leads to broken commitments, lost customer trust, or costly competitor sub-rentals. Instead, reply immediately: *"Our schedule check is temporarily unavailable; we have logged your request and our team will confirm availability within 15 minutes,"* and trigger an urgent staff alert.

