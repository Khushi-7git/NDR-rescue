# Dellivery NDR rescue

A single FastAPI service for handling failed cash-on-delivery attempts. It polls the Dellivery sandbox, opens a web conversation for each eligible NDR, and lets the desk review and take over conversations.

## Run locally

Use Python 3.11 or newer and a running PostgreSQL database.

~~~sh
python -m pip install -r requirements.txt
python -m uvicorn app.web.main:app --no-access-log
~~~

Set these values in the project’s `.env` before starting. Keep that file local.

| Variable | Purpose |
| --- | --- |
| `TMS_API_KEY` | Dellivery sandbox key |
| `DATABASE_URL` | PostgreSQL connection URL |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Optional intent classifier |
| `PILOT_FIXED_COST_INR` | Fixed pilot cost for the dashboard estimate |
| `LLM_COST_INR_PER_CALL` | Estimated cost per classifier call |
| `TWILIO_COST_INR_PER_MESSAGE` | Estimated cost per accepted Twilio message |

Open `/console` for the inbox. Each conversation has a customer chat link. The service creates its database tables on startup. Run one application process so the poller and TMS request budget are shared.

The console contains customer conversations and requires an access-controlled deployment before use with real customer data. The web chat creates a link for each NDR. Delivering that link through a customer portal or another outreach system requires an existing distribution channel.

## Optional WhatsApp Sandbox

Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, and `TWILIO_TEST_RECIPIENT` in `.env`. Use a joined sandbox recipient and WhatsApp addresses in `whatsapp:+<country-code><number>` format. The adapter polls inbound messages and sends replies through Twilio. It only routes the configured test recipient. Newly ingested matching NDRs get an initial message. Previously ingested conversations are not automatically sent again.

Twilio may reject messages outside its permitted session. Unconfirmed sends go to the desk and are not automatically repeated.

## How it works

- `app/channels/` passes messages to the shared agent and transports replies.
- `app/agent/` owns intent handling, language templates, STOP, validation, confirmation and decisions. The optional model sees only predefined signal labels.
- `app/tms/` is the only TMS client. It retries transient failures, respects the request budget and uses stable idempotency keys for writes.
- `app/db/` stores conversations, opt-outs and outgoing messages in PostgreSQL.
- `app/worker/` polls the feed and processes reminders and pending opt-outs.
- `app/web/`, `app/static/` and `app/console/` cover the server-rendered interface and desk views.

One reminder is issued after 60 minutes of inactivity. After another 60 minutes the conversation goes to the desk. STOP suppresses further messages and queues an opt-out retry if the TMS is unavailable. Re-attempt dates use India time and exclude Sundays.

Dashboard rescue counts represent confirmed rescue actions, such as re-attempts or address changes. They do not establish final delivery success or the brand’s RTO rate. Cost estimates require configured rates and use confirmed rescue actions as the denominator.

## Tests

~~~sh
python -m pytest -q
python -m scripts.evaluate path/to/sample_conversations.jsonl
~~~

The evaluation harness uses the pilot pack’s nested `gold` fields, a simulated TMS and a fixed Monday for relative dates. It reports aggregate matches only. It compares proposed actions and extracted fields. It does not validate real serviceability or delivery outcomes.

The sandbox API contract is at [Dellivery TMS](https://d2fx6o52qv8n2b.cloudfront.net/).
