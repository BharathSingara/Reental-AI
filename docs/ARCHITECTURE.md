# Rentline architecture

Rentline is a local rental-agent demo: a Python HTTP application serves the customer chat and staff dashboard, coordinates extraction and quotation rules, and persists workflow state in SQLite. The supplied business API owns sample rates and availability. Optional local Gemma provides extraction and conversational wording. See [data flow](DATA-FLOW.md) for request sequences, states and JSON examples, and [installation](../README.md) for setup.

## System diagram

```mermaid
flowchart LR
    Customer[Customer browser] --> Web[Frontend and HTTP API\napp.py - port 8080]
    Staff[Staff browser] --> Web
    Simulator[Provided chat simulator] -->|POST /webhook| Web
    Web --> Agent[Workflow and pricing\nagent/service.py]
    Agent --> Extract[Extraction and validation\nagent/model.py]
    Extract -->|Ollama mode| Ollama[Local Ollama + gemma4:e2b\nport 11434]
    Extract -->|Stub mode| Stub[Provided parser + English adapter]
    Agent -->|HTTP availability and rates| Business[Provided mock business API\nport 8001]
    Business --> CSV[Provided CSV fleet, rates, bookings]
    Agent --> Replies[Reply composition\nagent/replies.py]
    Replies -->|Ollama mode| Ollama
    Agent <--> DB[(SQLite\nrentline.sqlite3)]
```

## Components and ownership

| Component | Responsibility | Origin |
| --- | --- | --- |
| `web/`, `app.py` | Browser UI, webhook, customer polling and staff endpoints | Implemented |
| `agent/service.py` | Workflow, integer pricing, approvals, deduplication and audit | Implemented |
| `agent/model.py`, `agent/replies.py` | Extraction validation and grounded Gemma replies | Implemented |
| `mock/business_api.py`, `data/` | Sample daily rates and date-based availability | Supplied starter |
| `mock/chat_webhook.py`, `mock/stub_model.py` | Webhook simulator and deterministic parser | Supplied starter |
| `ai_draft/quote.py` | Original unreviewed draft; unused at runtime | Supplied starter |

## Data flow and persistence

Messages enter `POST /webhook`. The workflow checks `event_id`, extracts and merges rental details, rejects past or invalid dates, checks availability and rates, calculates the quotation, and applies approval rules. It composes a customer-safe reply and commits the response, quote and audit actions together. Staff decisions update pending quotes; customer polling retrieves saved messages through the backend, never directly from SQLite.

SQLite stores `events` (saved responses), `drafts` (incomplete structured details), `quotes`, `customer_messages` and `audit`. An in-process lock and `BEGIN IMMEDIATE` serialize writes; the transaction stays open during external calls. This favors a small reliable demo over high throughput. Duplicate events reuse committed responses across restarts.

## Agent controls

- Python owns money and authorization: inclusive days, 10% rental discount at 7+ days, delivery of ฿1,500 per unit, and 7% VAT rounded half-up. Approval is required above ฿50,000 after VAT or above 30 days.
- Start dates must be today or later using the backend's local date; approval rechecks the start date and seven-day quote validity. Pending amounts remain staff-only.
- Gemma extracts fields and generates framing around an immutable backend outcome. Invalid generated framing falls back to a labelled template. It cannot change prices or approve rentals.
- Business HTTP calls have three attempts with two-second timeouts. Failed checks never create a quote. Raw chat and sender contact fields are not persisted; audit records contain action references rather than message bodies.
- Staff endpoints require a bearer token. Customer conversation IDs are demo access secrets. Services bind to loopback; this is not production account authentication.

Run `python mock/business_api.py` and `python app.py --provider ollama --model gemma4:e2b`, with Ollama already running. Stub mode omits Ollama. Verify with `python -m unittest discover -s tests -v`. No real reservation, payment or external chat delivery is implemented.
