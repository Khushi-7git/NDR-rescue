# NDR rescue discovery

## Users and current process

Customers receive a chat after a failed cash-on-delivery attempt. They can request another slot, correct an address, switch to online payment or decline the shipment.

The NDR desk reviews conversations, takes over when needed and handles unanswered cases after one reminder. Operations needs a view of outcomes and cost. Couriers use the TMS result on the next run. The TMS team owns the sandbox contract and rate limits. Brands and legal require careful promises and immediate suppression after STOP.

Today the 40-person desk in Gurugram calls customers from a spreadsheet. About 18% of COD shipments fail on the first attempt. The desk reaches roughly 35%, often after return processing has started. A return costs the brand INR 150–200 in two-way freight.

## Success measures

Over four weeks, reduce pilot-brand RTO from 31% to below 24%, achieve re-attempt success above 70% and bring median resolution time below two hours. Aim to reach each eligible customer within 30 minutes. Track confirmed rescue actions, final delivery outcomes and cost per rescued shipment separately. The desk raised INR 10 per rescue as a finance threshold for explanation.

## Scope

- One FastAPI service with PostgreSQL and server-rendered chat and desk views.
- Poll open NDRs, deduplicate events and use the TMS client for all TMS requests.
- Shared agent decisions, fixed English, Hindi, Hinglish and Tamil replies, one reminder and desk takeover.
- Validate dates, slots and pincodes in code. Persist write keys before TMS calls and reuse them on retries.
- Optional Twilio WhatsApp Sandbox adapter.

## Non-scope

Kafka, microservices, production WhatsApp onboarding, payment collection, refunds, discounts and free-delivery promises are outside this pilot. The TMS sends payment links. Final delivered and RTO rates require outcome reconciliation with the TMS.

## Risks and dependencies

- The TMS is flaky and limited to 30 requests per minute per key. Lost write responses require the same persisted idempotency key on retry.
- Webhooks can drop events. Polling must continue and tolerate duplicate pages.
- Customer names, phones and addresses must stay out of model prompts and logs. STOP must suppress further messages even while the TMS is unavailable.
- Incorrect pincodes, ambiguous dates and abusive messages need deterministic handling and desk review.
- Web-chat outreach needs a distribution channel. Desk access and a running PostgreSQL instance are required before using real customer data.
- The temporary free Render skeleton can spin down. It serves health checks only and cannot meet the 30-minute outreach target.
