# Dellivery NDR Rescue architecture

One FastAPI instance serves an operator desk, a private customer chat and the evaluator API. The three clients use the same conversation state machine. The carrier decides whether a proposed change succeeded.

## System diagram

```mermaid
flowchart LR
    Poll[Polling worker] -->|Open NDR pages| TMS[Carrier sandbox]
    Eval[Evaluator] -->|AWB and tenant key, then chat turns| API[FastAPI]
    Desk[Authenticated operator] --> API
    Chat[Customer web chat] --> API
    API --> Engine[Desk orchestration]
    Poll --> Engine
    Engine --> Rules[Dialogue and brand policy]
    Rules -->|Eligible filtered phrase| AI[Optional Groq classifier]
    AI -->|Validated suggestion| Rules
    Engine -->|Consent and progress| DB[(SQLite WAL)]
    Engine -->|Pincode lookup and confirmed writes| TMS
    TMS -->|Shipment state| Engine
    DB -->|Case history and status| API
```

## From failed attempt to verified outcome

1. The polling worker reads one page at a time and advances the tenant cursor after ingestion. An evaluator start looks up the requested AWB with the supplied key. Retried starts for the same tenant and NDR reuse the case. A new NDR can have the same AWB.
2. The opening depends on the reason, courier remark, customer language and brand settings. The agent validates the date, named slot, address and serviceability locally. It reads the proposed action back to the customer. A correction invalidates consent. STOP takes priority.
3. Customer confirmation stages the plan in SQLite before carrier I/O. For a desk-owned case, the customer approves the operator's proposal in chat and the operator applies it. Other messages invalidate outstanding approval.
4. Each submitted step has a persisted operation ID and step index. A lost response triggers a retry with the same Idempotency-Key. The app checks the returned shipment and changed fields before advancing. A restart resumes the pending index. If verification remains uncertain, the case enters manual review. Check the shipment timeline before dispatch makes any correction.
5. The worker sends one reminder after silence and flags the case after another interval. The desk can take over at any time before closure or submission. The chat and desk fetch updates over HTTP.

## Data model

| SQLite table | Identity | Purpose |
| --- | --- | --- |
| cases | id, unique (tenant, ndr) | The tenant fingerprint scopes the shipment. The secret column holds the encrypted TMS key. JSON data carries the AWB, reason, brand, draft, proposal, approved changes, operation progress, reminders, opt-out and timestamps. |
| events | seq, indexed by cid and seq | Ordered timeline for each case with timestamp, event kind and a masked marker for messages. |
| messages | seq references events.seq | The body column stores encrypted chat for authorized participants. |
| contacts | cid references cases.id | Optional keyed fingerprint for opt-out matching when a trusted phone feed is enabled. |
| eval_links | id, unique cid | Opaque evaluator capability mapped to one case. The customer web link uses a separate chat secret. |
| cursor | tenant | Next page to poll. The scanner cycles through the open feed. |

## Evaluator contract and carrier operations

Enable both routes with `ENABLE_EVAL_ROUTES=1`. The [request and response examples](README.md#evaluator) use the exact JSON fields from the assessment.

| Method and path | Purpose |
| --- | --- |
| POST /api/eval/conversations | Validate the caller's sandbox tenant and open shipment. Return conversation_id and messages. |
| POST /api/eval/conversations/{id}/messages | Accept text and return messages after processing, including synchronous carrier writes. STOP returns an empty list. |
| GET /v1/ndr | Poll open reports or look up an AWB. |
| GET /v1/pincodes/{pin} | Verify validity and serviceability before an address proposal and again before submission. |
| POST /v1/shipments/{awb}/{step} | Supported step names are `reattempt`, `address`, `payment-mode`, `rto` and `opt-out`. The TMS owns prepaid collection. |

The sandbox adapter implements these operations in [tms.py](tms.py). The optional classifier can suggest an intent, relative day and slot. The service checks brand rules, consent, credentials and writes. No carrier credentials or shipment records enter model prompts.

## Trade-offs and limits

- **Single worker.** SQLite transactions protect local state. In-process locks serialize related changes and coordinate the rolling request budget. Replication would require shared locking, scheduling and rate limits. Keep one worker and a persistent volume for this pilot.
- **Polling.** Pagination tolerates lost callbacks. The 30-request rolling minute per credential and changes to the open queue can delay discovery. The next scan picks up missed cases.
- **Recovery.** Address and booking can be separate carrier writes. A verified first step stays recorded if the second fails. Review uncertain writes against the carrier record before sending another instruction.
- **Privacy.** Keep DATA_KEY stable and separate from the volume. Chat bodies and provider keys use Fernet. Operational address fields remain in case state. Protect the database, journals and backups. Disable access logging because evaluator paths contain capabilities. The shared desk login limits attribution to individual staff.
- **Model availability.** Local rules own confirmation and STOP. Unknown phrases can require clarification or desk review when the model is disabled or rate-limited. Replies use validated fields and localized templates.
- **Measurement.** A verified re-attempt is an early rescue indicator. Actual delivery and RTO rates need later carrier scans. The [discovery note](docs/discovery.md) specifies the cohort and measurement window.

