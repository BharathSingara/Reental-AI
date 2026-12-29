# Rentline web demo

Run from `rentline-starter` on Windows:

```powershell
.\run.ps1
```

Open http://127.0.0.1:8080. The script starts the supplied business API and the agent. Copy the **Staff token** printed in the terminal into **Staff workspace** to review pending quotes. Stop with Ctrl+C. The launcher uses Python on PATH, or the bundled Codex Python runtime available on this machine. No packages need installing.

On any machine with Python 3.10+, use two terminals instead:

```text
python mock/business_api.py
python app.py
```

## Try the full workflow

1. Click **Rent an excavator**, then Send. A 3-day rental produces a ฿17,013 quotation.
2. Click **Get a crane quote**, then Send. The ฿52,430 quotation stays hidden from the customer pending review.
3. Open **Staff workspace**, enter the terminal token and click **Approve**. Return to the rental assistant: the approved quote appears automatically (within 5 seconds). **Reject** updates the customer status without exposing the quote.
4. Try a start date before today: the request is rejected and asks for today or a later date. No quote is produced.
5. Use **New conversation** for an independent request. Thai starter scenarios work too. Incomplete requests ask for missing details; follow-up messages can supply them.

The built-in UI suggestions use a date one week ahead from the backend local date. Rental starts before today are rejected. Original historical fixtures are preserved and their automated tests use an injected fixed clock. Quotes do not book, hold or reserve equipment. Customer quote status survives refresh through a per-tab conversation ID; raw chat text and sender contact details are not retained.

## Use Gemma 4 locally (optional)

Install [Ollama](https://ollama.com/download), then download a model using its official [Gemma 4 library](https://ollama.com/library/gemma4):

```text
ollama pull gemma4:e2b
```

Keep Ollama running locally. Stop the app, then launch:

```powershell
.\run.ps1 -Provider ollama -Model gemma4:e2b
```

Or `python app.py --provider ollama --model gemma4:e2b` with the mock API in a separate terminal. Choose a larger tag only if your hardware supports it. Downloads are several GB; inference speed and memory use depend on hardware and context length. The UI shows the configured provider. An extraction outage gives a safe error. Response-generation failure preserves the verified result and uses a labelled SAFE FALLBACK. Extraction uses Ollama's local JSON chat API and validates rental fields. A second call generates conversational wording from a public outcome summary, without contact details, raw customer instructions or pending amounts. The verified backend outcome is inserted unchanged. Message labels identify accepted model wording versus fallback. Pricing and staff approval always remain in backend code.

Gemma weights and Ollama were not installed as part of this implementation. Adapter behavior is tested with a simulated Ollama response; real Gemma inference requires the installation above.

## Verify

```text
python -m unittest discover -s tests -v
python mock/chat_webhook.py --all
```

The webhook script needs both services running. Event IDs are durable: rerunning the same scenarios returns saved responses without generating another quotation. For a fresh isolated demo, use `python app.py --db another-demo.sqlite3`.

This is a loopback-only demo. Staff endpoints require a bearer token; each app start generates one unless `STAFF_TOKEN` is set. Customer conversation IDs act as demo access secrets, not production authentication. Before public deployment add authenticated customer accounts, individual staff identities, TLS, rate limiting, and a delivery mechanism for external chat platforms. Here, approved quotes are delivered through UI polling; the mock webhook has no outbound delivery API.


