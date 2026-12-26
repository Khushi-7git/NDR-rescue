# Architecture

```mermaid
flowchart LR
  TMS[(TMS sandbox)] --> P[Poller] --> DB[(PostgreSQL)]
  C[Web chat] --> A[Shared agent]
  E[Eval endpoints] --> A
  W[Twilio, optional] --> A
  A --> DB
  A --> TMS
  A -. masked text .-> L[LLM]
  D[Desk console] --> DB
```

## Data model

`conversations` (one per NDR, state as JSON), `messages`, `opt_outs` (hashed phone), `tms_operations` (idempotency keys), `shipment_timeline`, `channel_outbox`, `eval_keys` (encrypted).

## Trade-offs

- Rules decide first, so behaviour is predictable. The LLM is a fallback and often receives nothing, because masking is strict.
- One process and PostgreSQL, no queue service. The rate limiter is in memory, so run a single instance.
- Fixed templates prevent false promises but sound less natural.

## Failure handling

- TMS 429/5xx/timeout: capped retries with the same saved idempotency key.
- Unconfirmed write: no success message.
- LLM error: treated as unclear.

## Known limits

- Address parsing is the weakest part.
- Pending opt-outs from eval conversations are retried with the default key, which may fail.
- "Rescued" means the TMS accepted an action, not that the parcel was delivered.
