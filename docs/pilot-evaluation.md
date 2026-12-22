# Pilot conversation evaluation

The supplied 300-conversation dataset was evaluated locally with the simulated TMS. Customer turns and identifying fields were excluded from the report.

| Measure | Result |
| --- | --- |
| Proposed action matches | 268 / 300 |
| Date and slot matches | 97 / 97 |
| Full address matches | 33 / 55 |
| Invalid pincodes rejected | 8 / 11 |

The evaluator uses a fixed Monday for relative dates. It measures proposed actions and extracted fields, including requests awaiting confirmation. It does not measure delivery success.

Four examples labelled for a polite close contain STOP. The agent follows the client’s STOP rule and opts out. Other mismatches include loosely formatted addresses and unrecognized language. The desk should review these cases before a pilot rollout.

Sandbox checks confirmed the documented response fields for re-attempts, address changes, payment switching, returns and opt-out. A repeated re-attempt with the same idempotency key returned the same scheduled attempt.

PostgreSQL integration was not exercised locally because no database was reachable. The unit and web tests use local fixtures.
