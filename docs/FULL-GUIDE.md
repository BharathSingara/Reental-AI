# Rentline — local installation and user guide

*(See [README.md](../README.md) for the concise one-page overview.)*

Rentline is a construction-equipment rental demo with a customer chat interface, staff quotation approval dashboard, mock equipment API and SQLite storage. Everything runs on your own computer. All equipment and customer examples are synthetic.

**Default mode uses a deterministic stub, not Gemma.** Enable **Gemma 4 (`gemma4:e2b`)** through a separately installed local Ollama server to interpret messages **and generate conversational customer replies**. Python calculates prices and enforces approvals. The generated reply surrounds an immutable backend outcome with natural wording; it cannot replace the verified prices or status text. This is a rental assistant, not a general-purpose chatbot.

## Contents

- [1. Requirements](#1-requirements)
- [2. Install Python and open the project](#2-install-python-and-open-the-project)
- [3. Start locally without a model download](#3-start-locally-without-a-model-download)
- [4. Install and enable Gemma 4](#4-install-and-enable-gemma-4)
- [5. Use the customer and staff screens](#5-use-the-customer-and-staff-screens)
- [6. Settings and ports](#6-settings-and-ports)
- [7. Tests and webhook examples](#7-tests-and-webhook-examples)
- [8. Stop, restart, backup and reset](#8-stop-restart-backup-and-reset)
- [9. Troubleshooting](#9-troubleshooting)
- [10. Project structure and limitations](#10-project-structure-and-limitations)
- [11. Architecture and data flow](#11-architecture-and-data-flow)

## 1. Requirements

| Component | Required? | Purpose |
| --- | --- | --- |
| Python 3.10 or newer | Yes | Backend, mock API and tests |
| Modern browser | Yes | Chrome, Edge, Firefox or Safari |
| Ollama and Gemma 4 model weights | Only for Gemma mode | Local message extraction and reply generation |
| Internet | During software/model downloads | Normal stub use is offline; downloaded local Gemma can run offline |

No Node.js, npm, pip packages, Docker, cloud account or paid API key is needed. SQLite comes with Python. The frontend is served by the Python backend; there is no separate frontend build or server.

## 2. Install Python and open the project

### Windows

1. Download Python 3.10+ from [python.org](https://www.python.org/downloads/).
2. Install it with the option to add Python to PATH, if offered.
3. Open a **new PowerShell terminal**, change to the `rentline-starter` folder, and verify:

```powershell
cd rentline-starter
python --version
```

If your installation provides `py` instead, verify with `py --version` and substitute `py` for `python` in the manual commands below. All relative commands assume `rentline-starter` is your current directory.

### macOS / Linux

Install Python 3.10+ for your operating system and verify `python3 --version`. Open a terminal in `rentline-starter` and use `python3` in place of `python`.

## 3. Start locally without a model download

First stop any existing copy of the demo that is already using ports 8001 or 8080. Start only one copy of each service.

### Option A: Windows launcher

```powershell
.\run.ps1
```

### Option B: two terminals (works on all platforms)

In terminal 1, from the project folder:

```text
python mock/business_api.py
```

In terminal 2, also from the project folder:

```text
python app.py --provider stub
```

Open **[http://127.0.0.1:8080](http://127.0.0.1:8080)**. The footer should show **Model · Deterministic stub**.

- [App configuration](http://127.0.0.1:8080/api/config): JSON with `provider` set to `stub`.
- [Mock rates](http://127.0.0.1:8001/rates): JSON listing the equipment rates.

## 4. Install and enable Gemma 4

Skip this section if you want the no-download stub demo.

| Model setting | Value |
| --- | --- |
| Model family | Google Gemma 4 |
| Default local Ollama tag | `gemma4:e2b` |
| Model server | Ollama at `http://127.0.0.1:11434` |
| Used for | Rental-detail extraction, then conversational reply generation |
| Installation | Install Ollama, then run `ollama pull gemma4:e2b` |
| Enable in this project | `python app.py --provider ollama --model gemma4:e2b` |
| Dependencies | Separate Ollama installation and downloaded weights; no Python Ollama package needed |

```text
ollama pull gemma4:e2b
python app.py --provider ollama --model gemma4:e2b
```

On Windows, you can also run `.\run.ps1 -Provider ollama -Model gemma4:e2b`.

## 5. Use the customer and staff screens

### Customer chat

Select **Rental assistant**, enter a request and press Send or Enter. Shift+Enter inserts a new line. The stub supports the supplied Thai messages and common English phrasing with explicit `YYYY-MM-DD` dates.

### Staff approval

1. Submit a quote > ฿50,000 or > 30 days (e.g., 5-day crane).
2. Select **Staff workspace**.
3. Copy the **Staff token** from the terminal running `app.py` and click **Unlock workspace**.
4. Choose **Approve** or **Reject**. Approved quotations appear automatically in **Rental assistant** within 5 seconds.

## 6. Settings and ports

| Setting | Default | How to change |
| --- | --- | --- |
| App/UI port | `8080` | `python app.py --port 8081` |
| Mock business API port | `8001` | `python mock/business_api.py --port 8002` |
| App's business API URL | `http://127.0.0.1:8001` | `python app.py --api http://127.0.0.1:8002` |
| Database | `rentline.sqlite3` | `python app.py --db demo.sqlite3` |
| Extraction provider | `stub` | `--provider stub` or `--provider ollama`; env `MODEL_PROVIDER` |
| Ollama model | `gemma4:e2b` | `--model gemma4:e2b`; env `OLLAMA_MODEL` |
| Business date override | System local date | `--today 2026-12-01` or env `RENTLINE_TODAY` |
| Staff access token | Random per app start | Set `STAFF_TOKEN` environment variable |

## 7. Tests and webhook examples

```text
python -m unittest discover -s tests -v
```

For live simulator replay of the fixed December 2026 fixtures (`scenarios.json`):

```text
python mock/business_api.py
python app.py --provider stub --today 2026-12-01
python mock/chat_webhook.py --all
python mock/chat_webhook.py S1 --twice
```

To simulate a business API outage:

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8001/_chaos' -Method Post -ContentType 'application/json' -Body '{"mode":"down"}'
Invoke-RestMethod -Uri 'http://127.0.0.1:8001/_chaos' -Method Post -ContentType 'application/json' -Body '{"mode":"ok"}'
```

## 8. Stop, restart, backup and reset

Stop with `Ctrl+C`. Requests, quotations, decisions and audit actions survive restarts in SQLite. To start a fresh isolated demo without deleting old records, pass `--db fresh-demo.sqlite3`.

## 9. Troubleshooting

- **Port already in use:** Stop the running process on ports `8001` or `8080`, or pass `--port` / `--api`.
- **Past-date rejection on simulator scenarios:** Pass `--today 2026-12-01` when replaying `scenarios.json`.
- **Staff token rejected:** Copy the token printed by the currently running `app.py` process.

## 10. Detailed docs

- [Architecture](ARCHITECTURE.md)
- [Data flow](DATA-FLOW.md)
- [Quickstart](QUICKSTART.md)
- [AI-use note](AI-USE.md)
- [Elective A: Tech-lead note](ELECTIVE-A-TECH-LEAD-NOTE.md)
- [Elective B: Monthly cost table](ELECTIVE-B-COST-TABLE.md)
