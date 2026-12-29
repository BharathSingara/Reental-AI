# Rentline — Equipment Rental Quote Agent

Safe, standard-library-only chat-to-quote automation agent for **ก้าวหน้า แมชชีนเนอรี เรนทัล** (80 machines across 2 yards). Built with Python 3 standard library only (`http.server`, `sqlite3`, `urllib`).

---

## 1. How to Run

Start the mock business API and agent in two terminals from `rentline-starter/`:

```text
python mock/business_api.py
python app.py --provider stub
```

- **Web UI (Customer Chat + Staff Workspace):** `http://127.0.0.1:8080` (copy the `Staff token:` printed in terminal to unlock Staff Workspace).
- **Replay historical `scenarios.json` fixtures live:** `python app.py --provider stub --today 2026-12-01` then `python mock/chat_webhook.py --all` (or `S1 --twice`).
- **Automated tests (29 tests):** `python -m unittest discover -s tests -v`
- **Optional local Gemma 4 mode:** `ollama pull gemma4:e2b` then `python app.py --provider ollama --model gemma4:e2b`.

---

## 2. Architecture

| Component | Purpose |
| --- | --- |
| `app.py` & `web/` | Local HTTP server (`:8080`), `/webhook` endpoint, customer polling (`/api/quotes`), token-gated staff endpoints (`/api/dashboard`, `/api/decision`), and static HTML/CSS/JS UI. |
| `agent/service.py` | Core workflow engine: `event_id` deduplication, integer pricing, approval routing, SQLite persistence (`events`, `quotes`, `drafts`, `customer_messages`, `audit`), and PII-free audit trail. |
| `agent/model.py` | Deterministic stub/English parser (`mock/stub_model.py`) or local Ollama extractor (`:11434`) with strict schema/date validation. |
| `agent/replies.py` | Grounded reply wrapper for Ollama mode; validates `{{outcome}}` placeholder and falls back to verified backend templates if unsafe. |
| `mock/business_api.py` | Supplied business system (`:8001`) serving `/machines`, `/rates`, `/availability`, and `/_chaos`. |

---

## 3. Data Flow

1. `POST /webhook` receives `{event_id, conversation_id, sender, text, ts}` and starts an atomic SQLite `BEGIN IMMEDIATE` transaction.
2. If `event_id` already exists (same `conversation_id`), returns the saved response immediately without creating a duplicate quote.
3. Extracts `{type, qty, start, days, end}`, merges any incomplete conversation `drafts`, and rejects past (`start < today`) or invalid dates before calling the business API.
4. If fields are missing, saves a draft and asks the customer. Otherwise calls `GET /availability` and `GET /rates` (up to 3 attempts, 2s timeout).
5. Computes integer pricing: `rental = rate × qty × days` (inclusive), `10%` floor discount if `days >= 7`, `delivery = 1,500 × qty`, `7%` VAT, `valid_until = +7 days`.
6. Routes `total > 50,000` or `days > 30` to `pending` (price hidden from customer until staff approve/reject via `/api/decision`); otherwise returns `sent` quote.

---

## 4. Agent Controls (Safety & Governance)

- **Deterministic financial & policy authority:** Python computes all prices, discounts, VAT, and approval thresholds—neither customers nor LLMs can apply discounts or self-approve (S9 injection ignored).
- **Pre-approval privacy:** Pending quote totals/details are omitted from webhook responses and `/api/quotes` until token-authorized staff approval.
- **Fail-closed availability & outages:** Never claims availability without a confirmed `/availability` check (`count >= qty`); API outages return `service_unavailable` with zero quotes issued.
- **Idempotency & PII protection:** Atomic `event_id` deduplication prevents double-quoting across retries/restarts; `sender` names, phone numbers, and raw chat text are excluded from `audit` and ordinary logs.

---

## 5. Supporting Documentation

- [Architecture](docs/ARCHITECTURE.md) · [Data Flow](docs/DATA-FLOW.md) · [Full Setup & Troubleshooting Guide](docs/FULL-GUIDE.md)
- [AI-Use Note](docs/AI-USE.md) · [Elective A: Tech-Lead Note](docs/ELECTIVE-A-TECH-LEAD-NOTE.md) · [Elective B: Monthly Cost Table](docs/ELECTIVE-B-COST-TABLE.md)
