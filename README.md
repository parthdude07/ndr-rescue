# Dellivery NDR Rescue

A last-mile desk can open a failed shipment, share its private web chat, watch a customer confirm a change and inspect the carrier response. One FastAPI process serves the desk, customer chat and assessment API. SQLite stores customer consent, operations and an ordered event trail. The core flow runs offline with synthetic cases. Groq can optionally interpret ambiguous replies.

[Architecture](ARCHITECTURE.md) · [Environment template](.env.example) · [Discovery and four-week scorecard](docs/discovery.md) · [Dialogue](dialog.py) · [Write path](service.py) · [Sandbox adapter](tms.py)

## Reviewer access

The public repository contains source and setup instructions. The [Docker deployment](#deploy-one-instance) needs a persistent volume and an HTTPS host. Public deployment and private-window verification of the hosted service are pending.

| Role | Where to go | How to sign in |
| --- | --- | --- |
| Demo operator | [Local desk](http://127.0.0.1:8000/) | Use HTTP Basic username **desk** and the password chosen during setup. Use **+ Demo cases** to populate a fresh demo. |
| Customer | Open **Customer chat** on a case and paste its full link into a private window. | The link includes a private token after the `#`. No separate customer account is required. |
| Automated evaluator | [Two evaluator endpoints](#evaluator) | Enable `ENABLE_EVAL_ROUTES=1`. Start with your own sandbox credential, then use the returned conversation ID. The evaluator needs no desk credentials. |

For a hosted test, share the deployment's **desk** password privately with the reviewer. Use a dedicated assessment instance with synthetic data. The desk can authorize writes with recorded consent. Leave TMS_API_KEY blank for demo cases. The evaluator still uses the tenant key supplied in its request.

## Feature status

| Area | Implementation and evidence |
| --- | --- |
| M1 · Discovery | [Pilot note](docs/discovery.md) covers users, workflow, scope, risks, baseline and four-week measures. |
| M2 · Carrier client | Polling, pagination, throttling, retry and idempotent writes. Tests simulate a booking that succeeds before the response disappears. |
| M3 · Customer chat | English, Hinglish, Hindi and Tamil. Collect and confirm a slot, address and landmark, prepaid request or return. One reminder precedes desk review for silence. |
| M4 · Write-back | Verify each TMS response, record the outcome and flag ambiguous operations for review. |
| M5 · Operations | Queue, filters, metrics, timeline, live chat and customer-approved operator proposals. |
| M6 · Safety | Masked audit messages, encrypted chat bodies, filtered model prompts, consent controls and STOP. |
| G1 · Replay and spend | [300-case replay](docs/replay.md) and ₹ per verified booking. Final delivery success requires subsequent scans. |
| G2 · Brand settings | BRANDS_JSON controls opening tone, permitted actions and language preferences. |
| Voice | Outside the pilot. The customer channel is web chat. |

## Run a five-minute demo

The server reads exported environment variables. The following commands create the required settings in your shell. For repeat use, copy [.env.example](.env.example) to an ignored file such as .env.local, set the values privately and export them before startup.

Use Bash and Python 3.12 with a fresh virtual environment. Run from this directory. Keep the generated values for later restarts of this database.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATA_KEY="$(python -c 'from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())')"
read -r -s -p "Choose a local desk password " OPS_PASSWORD
export OPS_PASSWORD
export REMINDER_SECONDS=20
python -m uvicorn main:create --factory --no-access-log
```

Visit http://127.0.0.1:8000/ and sign in as **desk** with the value of OPS_PASSWORD from your shell. Click **+ Demo cases**. These synthetic shipments use an in-memory provider. The desk shows a sandbox label when a TMS key is configured. Links open a web chat, with no WhatsApp delivery claim.

1. Select the Hinglish address issue. Open Customer chat in another window. Send `Address galat hai. Flat 8, Lake Road, Park ke paas, pincode 56003`. Correct the length with `Sorry, 560038 hai`. Check the city and read back the complete proposal. Send `haan`.
2. Send `kal shaam` or an allowed ISO date followed by `shaam` if tomorrow is Sunday. Try `yes, but make it Sunday` and verify there is no booking. Pick a valid date and slot again. Reply `haan`. Check the timeline for the two verified changes and the proxy counter for one booking. A single proposal can also combine the address and slot if you give both before confirming.
3. Run `python -m pytest -q -s -k commit_then_drop`. The mock records one provider-side booking and drops its response. The retry uses the persisted key and verifies the returned date and slot. With all responses lost, the case enters review and suppresses further automated bookings.
4. On a second case click **Take over**, send a desk reply and verify it on mobile. Enter `tomorrow morning` on a valid day and click **Propose change**. The customer must affirm in chat before **Apply approved** appears. Corrections need a fresh proposal. Send STOP on a third case. Inspect the opt-out event and closed composer. Leave another case silent for two reminder intervals.
5. **Ops head** asks why a courier received a wrong slot. **Engineer** checks the original failure, latest customer correction, confirmation, write times and shipment timeline together. Take over immediately, ask dispatch to hold the run, and freeze the affected action for the brand. Verify the actual booking before discussing a replacement. Get fresh consent and have authorized dispatch correct it if the shipment is still editable. Escalate a locked run. Search the same time window, brand and action for repeated bookings, wrong slots and mismatched consent. Reconcile each with dispatch and record corrections. Review the first-week measures in the discovery note.

### Bonus walkthrough

- **Cost per rescue.** After one verified booking, scroll to **Pilot cost per rescue**. Enter ₹2.55 for the channel, ₹0.45 for the model and ₹6 for staff and hosting. The desk shows ₹9 per verified booking and ₹1 below the ₹10 budget for this cohort. These values are illustrative. Change a queue filter to check that the full-cohort denominator stays fixed.
- **Brand rules.** For a fresh local demo, set `export BRANDS_JSON='{"Arc":{"tone":"formal","languages":["ta"],"allowed":["reattempt"]}}'` before launch. Open the Arc refusal and expand **Brand rules**. Check the formal Tamil opening, try a return and confirm the desk handles the restricted action. STOP remains available.
- **Languages and pincode.** In a fresh case, try `आज शाम` or `இன்று மாலை` on an eligible day. Verify the localized proposal and confirm in the same script. The local provider simulates a blocked `999999`. Use the [sandbox smoke test](smoke.py) for the real carrier pincode lookup and address write.
- **Offline evaluation.** Run [the replay](#verification) with the original archive. The [aggregate table](docs/replay.md) reports outcome and detailed checks by language and failure reason.

## AI usage log

| Phase | Tool | Work and verification |
| --- | --- | --- |
| Discovery and implementation | OpenAI Codex | Inspected the brief, kickoff notes and sandbox contract. Assisted with the dialogue rules, TMS client, persistence, UI and documentation. Checked behavior against the supplied pilot cases and disposable sandbox shipments. |
| Testing and review | OpenAI Codex | Added regression cases for corrections, multilingual consent, lost responses, tenant isolation, safety and quota exhaustion. Ran pytest, browser flows and the replay described under [Verification](#verification). |
| Optional runtime classification | Groq, openai/gpt-oss-20b | Interprets eligible ambiguous messages. The app checks structured output, permitted actions and consent. Simulated responses cover provider failures. The sample replay runs locally. |

Keep provider keys, pilot records and chat links out of public issues, screenshots and commits. The [architecture note](ARCHITECTURE.md) describes prompt filtering and case storage.

## Optional Groq fallback

Create a key on the [Groq free plan](https://console.groq.com/keys). The backend enables classification when GROQ_API_KEY is set at startup. Keep it in the server environment. For an existing local checkout with an ignored .env.local, add a line for GROQ_API_KEY there. Stop the old process before restarting on the same port.

```bash
set -a
source .env.local
set +a
.venv/bin/python -m tests.groq_smoke
.venv/bin/python -m uvicorn main:create --factory --no-access-log
```

The live smoke check uses one synthetic turn and an in-memory carrier. It verifies a proposed afternoon slot and checks that the booking waits for consent. In a fresh chat try “Could you swing by tomorrow after lunch?” Use “today” when tomorrow is Sunday. Look for “Groq classification” in Timeline. A proposal still needs explicit customer approval.

[groq_intent.py](groq_intent.py) uses Groq's [structured outputs](https://console.groq.com/docs/structured-outputs) with openai/gpt-oss-20b. The prompt uses approved words and a summary of the draft (whether a date is known and the slot category). Numbers, address collection, credentials and contact details stay local. For eligible delivery requests with unfamiliar words the filter replaces each unknown token with `[masked]`. A masked classification can only lead to a clarification. The model receives no raw conversation history or shipment records. The app renders replies in the customer's language from validated fields and controls consent, dates, allowed actions, STOP, serviceability and writes.

Try sending a valid ISO date, then “after my exams”, then “could you come after lunch?” The agent should ask for a time without guessing when exams end, then propose afternoon on the date you gave. Confirm with “yes” and check the timeline. Common shorthand such as “kl sham” and “tmrw mrng” also works offline on valid days. Two consecutive unrecognized replies flag the case for review and pause the bot. The desk can take over and STOP still works.

Missing keys, invalid model replies, timeouts and rate limits fall back to local rules. One process allows at most 6 attempts per minute and 80 per rolling day. HTTP 429 pauses new calls for at least 60 seconds and honors longer Retry-After values in seconds. The process caches up to 256 validated classifications by masked prompt digest and draft context. Counters and cache reset on restart. Run a single worker. Leave GROQ_API_KEY unset for a fully offline classifier during a high-volume replay. Free-tier availability is governed by the account's [actual limits](https://console.groq.com/docs/rate-limits). Keep the account on the free plan for zero model spend. Review [Groq data controls](https://console.groq.com/docs/your-data) before handling real traffic.

## Run against the sandbox

Create a disposable tenant using the sandbox documentation at https://em6eedf3kv.ap-south-1.awsapprunner.com/ with POST /v1/sandbox/tenants and a JSON name. Keep the returned api_key private. Set TMS_API_KEY for operator polling, then restart. The source switches automatically. Ingestion scans one page per interval, saves next_page after processing and cycles back to page one. The unique tenant fingerprint and ndr_id absorb overlapping pages. Mutable page offsets can delay cases until the next pass. Each ingestion writes an opening. Polling plus a two-second worker runs reminders, handoff and restart recovery. Link distribution is manual.

### Evaluator

The start payload uses `awb` and `tms_api_key`. The next request uses the returned `conversation_id` in place of `{id}`. The [carrier action names](ARCHITECTURE.md#evaluator-contract-and-carrier-operations) match the TMS paths.

Set ENABLE_EVAL_ROUTES=1 on the assessment service. With the default 0 the routes are absent. The following are HTTP bodies. Supply the actual key via a secret-aware client. The first lookup always uses the caller’s key against the live open NDR feed with the AWB filter. It checks the exact shipment and status, then deduplicates by provider NDR identity. A closed NDR without an open successor returns 404.

```http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"<AWB>","tms_api_key":"<private tenant key>"}
```

```json
{"conversation_id":"<opaque ID>","messages":[{"text":"<opening>"}]}
```

```http
POST /api/eval/conversations/{id}/messages
Content-Type: application/json

{"text":"tomorrow morning"}
```

```json
{"messages":[{"text":"<reply>"}]}
```

The ID is a bearer capability. An empty messages list means silence, including after STOP. The web chat separately requires a random X-Chat secret held in the link fragment. Operator routes under /api/ops use HTTP Basic. Evaluator-only cases stay isolated. A failed or uncertain evaluator write shows only an operation reference and state in the authenticated review list. If the same key and NDR already exist in the desk, the evaluator gets a separate capability for that case. Use separate tenant keys for testing and desk ingestion.

## Walk through one write

- **main.py** validates access and exact HTTP schemas. **dialog.py** detects script and common Roman Hindi, fills typed proposals, rejects unserviceable pincodes and invalid dates, and localizes read-back. A short explicit affirmation is valid only for the current proposal. A correction invalidates it. IST dates cover today through +3, excluding Sunday. Use comma-separated addresses with a house number, street, landmark and six-digit pincode. The existing city is fixed.
- **service.py** locks the case and commits the approved plan and random operation ID before network I/O. Each index supplies a stable Idempotency-Key. Each response must match the requested change. Every verified index advances durably. On restart a pending operation resumes at its first unverified index. A failed or uncertain result stays visible for manual inspection. A pending payment means the carrier has requested payment. The bot never creates a payment link.
- **tms.py** shares a rolling 30-per-minute budget per credential across poll, pincode checks, lookup and writes. It retries transport failures, 429 and 5xx up to three total attempts with exponential jitter and Retry-After. Permanent client errors fail immediately. An exhausted ambiguous operation goes to review. Check GET /v1/shipments/{awb} and its timeline before any external correction. The desk has no blind retry button.
- **web/** uses static HTML, CSS and browser JavaScript. Customer text renders through textContent. The desk refreshes every four seconds and chat every two seconds. A desk-owned case still receives inbound messages. Only STOP or a consented desk action can mutate it.

## Verification

| Area | Checks on 26 December 2026 |
| --- | --- |
| Discovery | The [pilot note](docs/discovery.md) covers desk workflow, trade-offs, targets and open questions. The demo above includes the wrong-slot response. |
| Integration | The App Runner sandbox returned 2,000 distinct cases over 40 pages. Rescanning page one preserved one opening per case. A client-side dropped success and an identical retry produced one provider booking. |
| Conversation and write-back | The live browser run checked Hinglish correction, pincode, address, booking, timeline and STOP. Container smoke checked both evaluator endpoints across all four languages, including duplicate confirmation, return and pending prepaid conversion. A separate live Groq and sandbox run verified a multi-turn clarification followed by exactly one booking. |
| Operator and safety | The offline browser run checked mobile chat, takeover, consent, filters, literal HTML rendering, metrics and the one-reminder handoff. Regression tests exercise credential isolation, operator restrictions and failed opt-out. |
| Engineering | 208 offline tests passed, including simulated Groq responses, multilingual opt-outs, ambiguous consent and corrected slots. Coverage.py measured 100% statement and branch coverage in the five backend modules listed below. Browser and provider checks run separately. SQLite retained five demo cases after a container restart. |

These results cover a local service and private sandbox tenants. Public HTTPS verification, hidden conversations and outbound calling are outside this run.

```bash
pip install pytest coverage httpx2
python -m coverage run --branch -m pytest -q
python -m coverage report -m main.py service.py dialog.py tms.py groq_intent.py
python evaluate.py /path/to/external-pilot.zip
```

[Aggregate replay results](docs/replay.md) cover 300 conversations. All matched action and strict checks. The external archive stays outside version control. The replay uses customer turns and metadata, a Monday IST clock to remove relative Sunday conflicts, a fake provider and two immediate worker ticks for silence. Gold enters scoring only. Strict checks include address fields, required pincode rejection, slot and relative date, reminder and handoff, polite closure and opt-out. Policy and redirect labels measure selected behavior. Sandbox serviceability, conversational quality and real deliveries require separate checks.

Test the desk in an isolated local database with Playwright. This check needs no credentials.

```bash
pip install playwright
python -m playwright install chromium
python -m tests.desk_browser
```

For live checks use disposable sandbox keys. Both scripts create and modify test shipments. Supply SMOKE_KEY through the environment. Start the assessment service with its eval flag enabled first. Use separate test tenants to avoid sharing the sandbox request limit across programs.

```bash
APP_URL=http://127.0.0.1:8000 python smoke.py
python -m tests.browser
```

The browser test starts a temporary local instance, ingests a freshly looked-up case into a disposable database, drives desktop and mobile Chromium, then verifies address, schedule, timeline and opt-out. The smoke script checks the exact JSON keys, verifies silence on opt-out, compares shipment timelines before confirmation and verifies the final date, slot and single booking. Allow time for the sandbox request limit. Repeat it on the assessment HTTPS URL after deployment.

## Deploy one instance

The Dockerfile runs the API and web UI together. Set the secrets from the [environment template](.env.example) in the hosting platform. Set DB_PATH=/data/rescue.db on the mounted volume. Use a fresh DATA_KEY for the assessment volume and keep the same key for all later starts.

```bash
docker build -t ndr-rescue:pilot .
docker run -d --name rescue -p 127.0.0.1:8000:8000 \
  -v rescue-data:/data -e OPS_PASSWORD -e DATA_KEY -e TMS_API_KEY -e GROQ_API_KEY \
  -e ENABLE_EVAL_ROUTES=1 ndr-rescue:pilot
curl -fsS http://127.0.0.1:8000/health
```

On a Docker host, attach the volume at /data writable by UID 10001. Route HTTPS to port 8000, allow outbound sandbox HTTPS and give requests enough time for the rolling quota. Run one process and one replica. Disable request and error payload logging, access paths, header capture and analytics at the reverse proxy. Inject secrets at runtime. Disable the evaluator routes after assessment. The image runs unprivileged.

### Private-window check before submission

1. Open the hosted HTTPS URL ending in /health in a fresh private window. Expect HTTP 200 and `{"ok":true}`.
2. Open the root URL, sign in as **desk** with the privately shared test password, and open a synthetic shipment. Paste its Customer chat link into another fresh browser session. Verify a reply appears in the desk and the timeline.
3. Run [smoke.py](smoke.py) with APP_URL set to the public origin and SMOKE_KEY supplied privately for a disposable sandbox tenant. This creates test shipments and verifies both evaluator routes through the public proxy.
4. Submit the service origin. Keep the private chat URL, API key and operator password out of the public README.

### Environment variables

In Bash, run `set -a`, then `source .env.local`, then `set +a` to load a trusted local copy. Quote JSON values in single quotes. Exported values apply to new processes.

| Variable | Meaning |
| --- | --- |
| OPS_PASSWORD | Required secret for desk login. Use a strong random value. |
| DATA_KEY | Required Fernet key. Preserve with the volume across restarts. |
| GROQ_API_KEY | Optional server secret. Leave empty for rules only. The host needs outbound HTTPS to api.groq.com when enabled. |
| TMS_API_KEY | Optional default sandbox tenant. Empty selects local demo. |
| ENABLE_EVAL_ROUTES | Defaults off. Set to 1 on the assessment deployment. |
| DB_PATH | Local rescue.db or /data/rescue.db inside Docker. Use a separate volume per environment. |
| REMINDER_SECONDS | 1800 by default. One more interval after the reminder triggers review. |
| POLL_SECONDS | 10 per page by default. |
| TRUST_CUSTOMER_PHONES | Default 0. Sandbox fixtures reuse dummy phone numbers. For a verified feed with stable customer numbers, set 1 before ingestion to extend local suppression across shipments in a tenant. Matching uses an HMAC of a normalized Indian mobile number keyed by tenant credential. Older cases without fingerprints and missing or masked numbers use AWB matching. |
| BRANDS_JSON | Optional profile map, e.g. `{"Example":{"tone":"friendly","language":"hi","languages":["hi","hinglish"],"allowed":["address","reattempt"]}}`. Tone selects a standard, friendly or formal opener. Supported language codes are en, hi, hinglish and ta. The preferred language wins within the list. Start new cases after restarting for tone and language changes. Action restrictions apply at proposal and write time. STOP always applies. |

SQLite keeps encrypted chat bodies and provider credentials under DATA_KEY. On startup, older transcript rows move into encrypted storage. The timeline shows event types and timestamps. Authorized participants can read messages in chat. Case state still contains operational address fields, consent and link capabilities for the lifetime of the pilot volume. Keep the volume and backups private and encrypted at rest. Preserve DATA_KEY across restarts. Use a backup before upgrading. The migration updates active rows, and old backups or SQLite journals may contain earlier plaintext. Keep DATA_KEY separately. At assessment end revoke sandbox access and remove the disposable volume and backups under the agreed retention policy. Conversation links last until deletion. The optional classifier receives only eligible individual phrases. Disable it by removing GROQ_API_KEY and restarting.

## Reading the desk

Contacted counts distinct NDRs with a web opening. Resolved counts the first verified operational change per NDR, including pending prepaid requests, excluding opt-out. The action counts can overlap. Median time uses ingestion and first verified change. The rescue proxy is cases with a verified booking divided by contacted cases. Actual successful deliveries require later scans. The cost panel divides combined channel and provider spend, model charges, staff and hosting by the number of distinct cases with a verified re-attempt. Enter totals for the full loaded cohort. Filters change the queue and leave the denominator fixed. Missing inputs count as zero after the first entry. Inputs stay in the open browser tab and reset on reload. For 100 chats, ₹50 outreach, ₹20 infrastructure, ₹20 desk time and ₹0 model charges yield ₹9 per booking at ten bookings. Freight savings require incremental delivered shipments against a control group.

### Pilot boundaries

Rule-based parsing favors explicit dates, day words and named slots. Unsupported paraphrases can need an agent. The external pack covers templated language. The desk uses one shared identity and trusted human replies. Logs exclude message bodies and keys. Authorized operators see customer data in the case itself. Single-process locking and throttling reset on a restart. Provider key retention and booking amendment semantics are unspecified. Manual review is required for ambiguous exhausted writes, out-of-city changes and corrections after a verified booking. STOP applies to existing and future cases for that tenant and AWB. A single provider write records the opt-out for the original shipment. Pending changes on related cases go to manual review. The demo provider resets on process restart. Use the sandbox to check persistence outside the app.
