<div align="center">

# 📦 Dellivery NDR Rescue
<img width="1917" height="912" alt="image" src="https://github.com/user-attachments/assets/c62a01d7-e162-4da2-94ad-24e3e690ce63" />


**An agent that rescues failed cash-on-delivery shipments through multilingual chat, and writes confirmed outcomes to the TMS.**

[![Health](https://img.shields.io/badge/Health-Check-2563eb?style=for-the-badge)](https://ndr-rescue-5k46.onrender.com/health/ready)
[![Architecture](https://img.shields.io/badge/Architecture-Read-7c3aed?style=for-the-badge)](ARCHITECTURE.md)
[![Discovery](https://img.shields.io/badge/Discovery-Read-ea580c?style=for-the-badge)](docs/discovery.md)

![Python](https://img.shields.io/badge/Python-FastAPI-009688) ![DB](https://img.shields.io/badge/DB-PostgreSQL_(Neon)-336791) ![Host](https://img.shields.io/badge/Host-Render-46E3B7)

India AI Open, Round 2 (FDE Build)

</div>

## 🔑 Test login

Username `desk` · Password `TODO_DEMO_PASSWORD` · sample data only.
A free host may take a while to answer the first request.

**Try it:** log in → pick a shipment → *Open customer chat* → ask for a new slot → confirm → watch the console update.

## 🧭 Judge test guide
 
**Setup (1 minute)**
1. Open [/health/ready](https://ndr-rescue-5k46.onrender.com/health/ready) and wait for `{"ready":true}`.
2. Open the [console](https://ndr-rescue-5k46.onrender.com/console) and log in.
3. Click a shipment with status `desk` (no reply moves it there). Click
   **Return to agent**, then **Open customer chat**.
 
**Use a different shipment for each scenario.**
 
| # | Scenario | Type in the chat | Expected |
| --- | --- | --- | --- |
| 1 | New slot | `kal shaam ko bhej do`, then `haan` | Asks to confirm, then reports the TMS result |
| 2 | Prepaid | `pay online`, then `yes` | Asks to confirm, then requests prepaid |
| 3 | Address | `address change`, then `House 12 Gandhi Road, near City Mall, 400013`, then `yes` | Collects details, checks the pincode, confirms |
| 4 | Not ordered | `I never ordered this`, then `yes` | Checks once, then requests a return |
| 5 | Abuse or complaint | `stop wasting my time` | Closes politely, no opt-out |
| 6 | Opt-out (do last) | `STOP` | No reply; that customer is blocked permanently |
 
If the TMS cannot confirm a write, or rejects it, the agent does not claim success and sends the case to the desk. Re-attempts are never on Sunday.
 
**Human takeover:** on a shipment page click **Take over**, type in the customer chat (the agent stays silent), choose a desk reply and click **Send reply**, then **Return to agent**.
 
<details>
<summary><b>Test the API and check the TMS (bash)</b></summary>
 
```sh
TMS=https://d2fx6o52qv8n2b.cloudfront.net
APP=https://ndr-rescue-5k46.onrender.com/api/eval/conversations
KEY=your_sandbox_key
 
# 1. create a failed delivery and note the "awb"
curl -X POST $TMS/v1/sandbox/ndr -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"reason_code":"CUSTOMER_NOT_REACHABLE","language":"hinglish","customer_name":"Test User"}'
# 2. start the conversation and note the "conversation_id"
curl -X POST $APP -H "Content-Type: application/json" -d "{\"awb\":\"AWB\",\"tms_api_key\":\"$KEY\"}"
# 3. reply, then confirm
curl -X POST $APP/CONVERSATION_ID/messages -H "Content-Type: application/json" -d '{"text":"kal shaam ko bhej do"}'
curl -X POST $APP/CONVERSATION_ID/messages -H "Content-Type: application/json" -d '{"text":"haan"}'
# 4. check the timeline (retry if the sandbox returns 500)
curl $TMS/v1/shipments/AWB -H "Authorization: Bearer $KEY"
```
 
Expected: one `REATTEMPT_SCHEDULED` entry.
 
</details>

## 🎯 Problem

About 18% of COD shipments fail on the first attempt. The desk reaches roughly 35% of customers, and each return costs the brand ₹150–200. The goal is to reach the customer quickly, fix what can be fixed, and record it for the courier's next run.

## 🗺️ How it works

```mermaid
flowchart LR
  T[(TMS sandbox)] --> P[Poller] --> D[(PostgreSQL)]
  C[Customer web chat] --> A[Shared agent]
  E[Test endpoints] --> A
  A --> D
  A -->|verified write| T
  A -. masked words only .-> L[Optional LLM]
  O[Desk console] --> D
```

```mermaid
sequenceDiagram
  participant C as Customer
  participant A as Agent
  participant T as TMS
  A->>C: Opener by failure reason and language
  C->>A: "kal shaam ko bhej do"
  A->>C: Date and slot, confirm?
  C->>A: "haan"
  A->>T: Re-attempt with idempotency key
  T-->>A: Confirmed
  A->>C: Request confirmed
```

```mermaid
stateDiagram-v2
  [*] --> active
  active --> resolved: TMS confirms
  active --> desk: unclear, unconfirmed or silent
  active --> ended: refusal to engage or abuse
  active --> stopped: STOP
  desk --> active: handed back
```

## ✨ Features

| Area | What it does |
| --- | --- |
| Actions | New slot, corrected address with pincode check, switch to prepaid, return (RTO) |
| Languages | English, Hindi, Hinglish, Tamil |
| TMS client | Retries, backoff, `Retry-After`, rate limit, pagination, saved idempotency keys |
| Safety | STOP opt-out, fixed reply templates, masked LLM input, hashed opt-out list |
| Follow-up | One reminder, then the desk |
| Console | Login, inbox, filters, timeline, takeover, metrics |
| Bonus | Pincode serviceability check; Hindi and Tamil script replies |

## ✅ Verification

| Check | Result |
| --- | --- |
| Automated tests (27 Dec) | 151 passed, using fakes for the TMS |
| Live re-attempt (27 Dec) | Hinglish request scheduled 2026-12-28 evening; timeline showed exactly one `REATTEMPT_SCHEDULED` |
| Development samples | 279/300 reported on 26 Dec, rules only, not held-out data |
| Extra challenge set | 49/51 reported |
| Live address, prepaid, RTO through the deployed app | tested |
| Live LLM call, web chat , takeover on the live site | verified |

## 🧪 Test API

Enabled with `EVAL_HOOKS=true`.

```http
POST /api/eval/conversations                 {"awb": "...", "tms_api_key": "..."}
POST /api/eval/conversations/{id}/messages   {"text": "..."}
```

The TMS key is stored encrypted and is not logged.

<details>
<summary><b>⚙️ Run locally</b></summary>

Python 3.11+ and PostgreSQL.

```sh
pip install -r requirements.txt
python -m uvicorn app.web.main:app --no-access-log
python -m pytest -q
python -m scripts.evaluate path/to/sample_conversations.jsonl
```

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL`, `TMS_API_KEY` | Database and sandbox access |
| `CHAT_SECRET` | 32+ random characters |
| `DESK_USER`, `DESK_PASSWORD` | Console login |
| `EVAL_HOOKS` | Enables the test API |
| `LLM_API_KEY`, `LLM_MODEL` | Optional xAI classifier |
| `TWILIO_*` | Optional WhatsApp Sandbox |
| `PILOT_FIXED_COST_INR`, `LLM_COST_INR_PER_CALL`, `TWILIO_COST_INR_PER_MESSAGE` | Cost estimate |

</details>

<details>
<summary><b>📁 Project structure</b></summary>

```
app/agent     decisions, language, safety, masking
app/tms       the only TMS client
app/db        PostgreSQL store
app/channels  chat and WhatsApp transport
app/console   desk login and views
app/web       routes, test API, templates
app/worker    polling and reminders
tests/  scripts/  docs/
```

</details>

## 🛠️ Build journey

| Date | Step |
| --- | --- |
| 23 Dec | Repository, durable TMS writes, deploy skeleton |
| 23–26 Dec | Agent, chat, console, evaluation, STOP and abuse fixes |
| 26 Dec | Full app committed; Neon database linked |
| 27 Dec | Deploy command fixed, UI refreshed, deployed on Render, live re-attempt verified |


## 🤖 AI usage log

- **Codex:** wrote and edited most application code.
- **Claude:** planning, review, masking module, console login, test API, UI theme and README.

## 📄 License

See [LICENSE](LICENSE).
