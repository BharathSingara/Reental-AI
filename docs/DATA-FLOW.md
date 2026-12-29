# Rentline data flow

This document describes the implemented behavior, including duplicate messages, incomplete requests, unavailable equipment, human approval and model fallback. Component responsibilities and ownership are in [ARCHITECTURE.md](ARCHITECTURE.md); run instructions are in the [README](../README.md). Mermaid diagrams render in compatible Markdown viewers such as GitHub.

## 1. New customer request

```mermaid
sequenceDiagram
    actor Customer
    participant UI as Browser / chat simulator
    participant API as app.py :8080
    participant Agent as Service
    participant DB as SQLite
    participant Model as Ollama :11434
    participant Business as Mock API :8001
    Customer->>UI: Equipment, quantity and dates
    UI->>API: POST /webhook with event_id
    API->>Agent: handle(event)
    Agent->>DB: BEGIN IMMEDIATE; look up event_id
    alt Event already committed
        DB-->>Agent: Saved response
        Agent->>DB: Log duplicate_ignored; commit
        Agent-->>API: Same saved response
    else New event
        Agent->>DB: Log request_received
        Agent->>Model: Extract rental fields (Ollama mode)
        Model-->>Agent: Structured JSON
        Agent->>DB: Load any incomplete conversation draft
        Note over Agent: Validate fields, inclusive dates and start >= today
        Agent->>Business: GET /availability?type=...&from=...&to=...
        Business-->>Agent: Count and machine IDs
        Agent->>Business: GET /rates (only if sufficient availability)
        Business-->>Agent: Daily rates
        Note over Agent: Calculate totals and decide sent versus pending
        Agent->>DB: Insert quote and audit actions
        Agent->>Model: Generate framing from public outcome only
        Model-->>Agent: JSON reply with outcome placeholder
        Note over Agent: Validate wording and insert immutable backend outcome, or fallback
        Agent->>DB: Save customer message and event response; commit
        Agent-->>API: Customer-safe response
    end
    API-->>UI: HTTP 200 + JSON reply
    UI-->>Customer: Message and permitted quote details
```

The successful path above assumes complete valid details and sufficient stock. In stub mode, local parsing replaces the extraction call and backend templates replace generated framing. Both modes share the same pricing, date validation and approval code.

## 2. Validation and outcome branches

```mermaid
flowchart TD
    Input[New message] --> Extract[Extract, merge draft and validate]
    Extract --> Past{Start date before today?}
    Past -->|Yes| Invalid[invalid_request / past_date\nClear stale dates from draft\nNo business API call or quote]
    Past -->|No| Missing{Required details missing?}
    Missing -->|Yes| Draft[needs_details\nSave structured draft and ask for missing fields]
    Missing -->|No| Check[Check mock availability]
    Check -->|Dependency failure| Failure[service_unavailable\nNo availability claim or quote]
    Check --> Stock{Available count >= quantity?}
    Stock -->|No| Unavailable[unavailable\nReport count and ask for alternatives\nNo quote]
    Stock -->|Yes| Rate[Fetch rate and calculate quote]
    Rate -->|Dependency failure| Failure
    Rate --> Approval{Total > 50000 THB\nor days > 30?}
    Approval -->|Yes| Pending[pending\nSave staff-only quote\nCustomer receives review notice]
    Approval -->|No| Sent[sent\nCustomer receives quotation]
    Invalid --> Compose[Compose public reply; save event and audit; commit]
    Draft --> Compose
    Failure --> Compose
    Unavailable --> Compose
    Pending --> Compose
    Sent --> Compose
```

Invalid extraction or malformed rental fields also produce `invalid_request`. Malformed webhook envelopes are rejected at the API boundary with HTTP 400 rather than entering the quotation workflow. Business outcomes such as `needs_details` and `service_unavailable` are returned as HTTP 200 with a status and reply so the chat platform can deliver the message.

## 3. Staff review and delivery

```mermaid
sequenceDiagram
    actor Staff
    participant UI as Staff dashboard
    participant API as app.py :8080
    participant Agent as Service
    participant DB as SQLite
    participant Model as Ollama :11434
    participant Customer as Customer browser
    Staff->>UI: Enter staff token
    UI->>API: GET /api/dashboard with Bearer token
    API->>Agent: dashboard()
    Agent->>DB: Read quotes, counts and recent audit
    DB-->>Agent: Quote rows and audit
    Agent-->>API: Staff-only dashboard data
    API-->>UI: Staff-only quote details
    Staff->>UI: Approve or reject a pending quote
    UI->>API: POST /api/decision with Bearer token
    API->>Agent: decide(quote_id, decision)
    Agent->>DB: BEGIN IMMEDIATE; read pending quote
    Note over Agent: Reject repeated decisions; validate expiry; approval also checks rental start
    Agent->>DB: Set sent or rejected; record staff decision
    Agent->>Model: Compose decision message from public outcome
    Note over Agent: Model failure uses verified backend fallback
    Agent->>DB: Save decision message; commit
    Agent-->>UI: Updated status
    Customer->>API: GET /api/quotes?conversation_id=... (every 5 seconds)
    API->>Agent: customer_quotes(conversation_id)
    Agent->>DB: Read permitted quotes and saved messages
    DB-->>Agent: Saved quote/status data
    Agent-->>API: Customer-safe response
    API-->>Customer: Permitted quote details and saved reply
```

Pending and rejected customer responses omit quote amounts and itemized details. After approval, the customer can read the full saved quote. Polling never calls Gemma. No outbound WhatsApp/email sender exists; delivery here means the customer UI retrieves the message. Approval does not recheck availability or reserve machines.

```mermaid
stateDiagram-v2
    [*] --> sent: Within standard limits
    [*] --> pending: Staff review required
    pending --> sent: Staff approves
    pending --> rejected: Staff rejects
```

These are stored quotation states. `needs_details`, `invalid_request`, `unavailable` and `service_unavailable` are request outcomes, not quote states. Expired quotes are not automatically moved to a separate state; the decision endpoint rejects expired quotes. Failed decisions leave the stored status unchanged.

## 4. Data contracts

Use a start date on or after the backend's current local date. The dates below are illustrative and must be changed when they become historical.

### Webhook input

```json
{
  "event_id": "evt-example-001",
  "conversation_id": "conv-example-001",
  "sender": {"name": "Demo Customer", "phone": "0800000000"},
  "text": "I need 1 excavator starting 2027-01-05 for 3 days",
  "ts": "2026-12-16T18:00:00+05:30"
}
```

This is the supplied platform format. The implemented handler requires nonempty `event_id`, `conversation_id` and `text`; `sender` and `ts` are accepted metadata and do not control pricing or authorization. The browser creates UUIDs and uses one per-tab conversation ID. The backend reuses the original response for an already committed event ID in the same conversation.

### Validated extraction shape

```json
{
  "type": "excavator",
  "qty": 1,
  "start": "2027-01-05",
  "end": "2027-01-07",
  "days": 3,
  "qty_explicit": true,
  "missing": []
}
```

`end`, `days` and validation metadata are normalized by Python. Model output is not trusted as an authorization or pricing instruction.

### Customer response while awaiting approval

```json
{
  "status": "pending",
  "reply": "Your request has been sent to our team for approval. Your quotation will appear here after approval.",
  "quote_id": "Q-EXAMPLE001",
  "reply_source": "fallback"
}
```

There is no `quote` or total in this response. For an accepted generated reply, `reply_source` is `ollama` and `reply_model` identifies the model; stub mode uses `template`. The example quote ID is illustrative.

### Staff decision

`POST /api/decision` requires `Authorization: Bearer <staff-token>` and `Content-Type: application/json`:

```json
{"quote_id": "Q-EXAMPLE001", "decision": "approve"}
```

Successful response:

```json
{"status": "sent"}
```

### Past-date rejection

```json
{
  "status": "invalid_request",
  "reason": "past_date",
  "reply": "The rental start date is in the past. Please choose 2026-12-16 or a later date. No quotation has been issued.",
  "reply_source": "fallback"
}
```

The earliest accepted date is computed at request time; the example wording above is not a fixed production date.

## 5. Storage and model boundaries

| Table | Stored information | Used by |
| --- | --- | --- |
| `events` | Event ID, conversation ID, committed JSON response, creation time | Duplicate protection and response replay |
| `drafts` | Conversation ID and incomplete structured rental fields | Follow-up extraction/merging |
| `quotes` | Quote ID, originating event/conversation, priced details, status and timestamps | Customer quotes and staff decisions |
| `customer_messages` | Quote ID, status and saved reply/source/model | Customer polling and decision delivery |
| `audit` | Action, reference ID and timestamp | Staff activity trail |

Extraction receives raw message text through local Ollama. The separate reply call receives only public status, verified outcome and language; it does not receive raw customer instructions, sender metadata or pending amounts. Python inserts the authoritative outcome into the generated `{{outcome}}` placeholder. Invalid framing or a failed call uses a safe fallback. The validator constrains wording but is not a general proof of natural-language correctness.

Raw chat and sender contact fields are not stored as dedicated application records or included in ordinary audit output. Quote details, structured drafts and customer replies are durable local data. The database and staff startup token should be treated as private project files.

The workflow holds an in-process lock and a SQLite write transaction across extraction, business HTTP calls and reply composition. It commits the result atomically, including business-error outcomes. A crash before commit leaves no committed event, so redelivery can retry. This serializes requests and is a scalability limitation. There is no durable background queue, booking reservation or retry scheduler in this local implementation.
