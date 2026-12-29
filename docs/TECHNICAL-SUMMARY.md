Git author name and email# Rentline — Technical Submission Summary

## 1. Implementation Overview

- **Runtime:** Python 3 standard library only (`http.server`, `sqlite3`, `urllib.request`, `json`, `hmac`, `secrets`); no external dependencies or outbound network calls outside `127.0.0.1`.
- **Entry point (`app.py`) & UI (`web/`):** Serves `POST /webhook`, customer quote polling (`GET /api/quotes`), configuration (`GET /api/config`), and Bearer-token-protected staff endpoints (`GET /api/dashboard`, `POST /api/decision`), plus the single-page Customer Chat and Staff Workspace UI.
- **Core workflow (`agent/service.py`):**
  - Enforces atomic `event_id` deduplication via SQLite `BEGIN IMMEDIATE` across `events`, `quotes`, `drafts`, `customer_messages`, and `audit`.
  - Queries `GET /availability` and `GET /rates` on `http://127.0.0.1:8001` (bounded 2s timeout, up to 3 attempts); fails safely with `service_unavailable` and zero quotes during outages.
  - Computes integer pricing (`rental = rate × qty × inclusive_days`, 10% floor discount for `days >= 7`, `delivery = 1,500 × qty`, 7% integer VAT, 7-day validity).
  - Enforces strict approval gating (`total > 50,000` THB or `days > 30`): pending totals remain hidden from the customer until staff approve.
  - Excludes customer names, phone numbers, and raw message bodies from `audit` and application logs.
- **Extraction & grounded replies (`agent/model.py`, `agent/replies.py`):** Supports the deterministic stub/English parser by default or optional local Ollama (`gemma4:e2b`), with strict field/date validation and `{{outcome}}` placeholder verification + safe template fallback.

---

## 2. How to Run & Verify

Run all commands from `rentline-starter/`:

### Automated Test Suite (29 tests)
```text
python -m unittest discover -s tests -v
```
Covers all 9 scenarios (S1–S9), concurrent & restarted duplicate webhooks, API outage handling, pre-approval privacy, staff authorization, pricing boundaries, follow-up drafts, and simulated Ollama fixtures (`tests/test_agent.py`, `tests/test_replies.py`, `tests/test_mocks.py`).

### Live End-to-End & Simulator Replay
Start the mock business API and agent in separate terminals:
```text
python mock/business_api.py
python app.py --provider stub --today 2026-12-01
```
*(Note: `--today 2026-12-01` or `RENTLINE_TODAY=2026-12-01` is optional for replaying the fixed December 2026 fixtures in `data/scenarios.json`. Without it, the app uses the live system date and rejects historical start dates.)*

Then run the supplied chat simulator:
```text
python mock/chat_webhook.py --all
python mock/chat_webhook.py S1 --twice
```

### Web UI (Customer Chat & Staff Approval)
1. Open `http://127.0.0.1:8080`.
2. Send a high-value quote (e.g., 5-day crane) in **Rental assistant** — the total stays hidden while `pending`.
3. Switch to **Staff workspace** and enter the `Staff token:` printed in the `app.py` terminal to approve or reject.
4. Return to **Rental assistant** to see the approved quote appear automatically.

---

## 3. Deliverables & File Map

| Deliverable | File |
| --- | --- |
| One-page README (run, architecture, data flow, controls) | `README.md` |
| Architecture & agent controls | `docs/ARCHITECTURE.md` |
| Data flow & state contracts | `docs/DATA-FLOW.md` |
| Extended setup & troubleshooting guide | `docs/FULL-GUIDE.md` |
| AI-use disclosure (≤ 1 page) | `docs/AI-USE.md` |
| **Elective A:** Tech-lead review of `ai_draft/quote.py`, 5 tickets, Q1–Q2 | `docs/ELECTIVE-A-TECH-LEAD-NOTE.md` |
| **Elective B:** Monthly cost table (1,500 req/mo) & Q3 scaling plan | `docs/ELECTIVE-B-COST-TABLE.md` |
| Automated tests (29 passing) | `tests/test_agent.py`, `tests/test_replies.py`, `tests/test_mocks.py` |
