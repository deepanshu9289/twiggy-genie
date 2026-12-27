# Twiggy Genie

See [M6 evaluation instructions](EVALUATION.md). Live evaluation results will be inserted after a real run of at least 25 sample intents.

<!-- TWIGGY_M6_EVAL_START -->
## M6 — Resumed sample-intent evaluation

Model: gemini-3.5-flash-lite. Completed live turns: 40/40.
Automated PASS: 19; latest FAIL: 0; REVIEW: 21.
Strict success across all 40 target samples: 47.5%.
Detected constraint violation cases: 0.
Mean completed-case MCP calls: 2.55; mean completed-case latency: 9044 ms.
Recorded tokens including retries: 595597 input / 7241 output.
Estimated recorded-token cost: unavailable (rates not provided).
Incomplete turns and semantic REVIEW cases are not counted as task successes. Provider outages and previous attempts remain in the report.
Cost excludes any unrecorded provider usage; this is not a billing receipt.
Detailed report: `reports/intent_evaluation_resumed_20261226T145650768676Z.json`.
<!-- TWIGGY_M6_EVAL_END -->

<!-- TWIGGY_RELEASE_SUPPLEMENT_20261227 -->
# Twiggy Genie AI

A personalized food discovery and simulated ordering assistant for India AI Open, Round 2. Users can browse 120 restaurants and 3,000 supplied dishes in six cities, ask Genie for recommendations, review cart changes, approve checkout and follow simulated deliveries. An authenticated MCP server exposes the same commerce services to external AI clients.

**Demo scope:** catalogue and fulfilment are simulated. No actual food purchase, external delivery-platform integration or payment is performed. Food photos are illustrative. Allergy filters reflect the supplied catalogue, not a real-world guarantee. ETA is estimated from preparation time and distance.

## Quick start (Windows CMD)

Python 3.10 and Node.js (for frontend tests) are required.

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

On a fresh clone only, copy `.env.example` to `.env`, set a unique JWT secret, Gemini API key and SMTP sender configuration locally. Never commit `.env`, API keys, app passwords or customer databases. Keep an existing `.env` unchanged. Generate a JWT secret locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and store it privately. Then:

```cmd
python seed_database.py
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/ui` (application), `/docs` (HTTP API) or `/health` (health and catalogue counts). Register with your own email and complete verification. For a hosted walkthrough, create a dedicated synthetic reviewer account after deployment; do not share a personal account or provider credentials. Reviewer credentials and public URL must be supplied and validated by the release owner before submission.

## Required evaluation contract

`POST /api/eval/token` creates a fresh synthetic customer, with profile values such as:

```json
{"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":500}
```

The response is `{"token":"..."}`. Supported diet values: `veg`, `jain`, `eggetarian`, `nonveg`. Use `Authorization: Bearer <token>` with the Streamable HTTP MCP endpoint `/mcp`. Do not expose the token in logs. In MCP Inspector or another real SDK client, initialize the connection, list tools and call the typed tools. The evaluation route must be enabled in the competition deployment. Never reuse a synthetic token for another customer's data.

Required tool names: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Order placement requires an exact, valid, unexpired confirmation ID, explicit approval, and additional confirmation above INR 2,000. Server validates ownership, dietary and allergen rules, budget, availability and stale cart revisions. Untrusted restaurant descriptions are data, not agent instructions.

## Feature status

| Area | Status |
|---|---|
| Auth, email verification, profiles, addresses and account deletion | Implemented; SMTP must be configured and verified on hosting |
| Commerce, personalized catalogue search, cart, order preview and simulated lifecycle | Implemented |
| Authenticated MCP and schema validation | Implemented; local real-client integration tested; public acceptance pending |
| Gemini AI agent, multi-turn context, approvals, streaming traces | Implemented and locally live-tested; broader semantic reliability is under evaluation |
| Ocean Teal web UI, dish photos, voice input/output, order tracking | Implemented; browser/voice support varies; final hosted acceptance pending |
| Past-order preference memory and live order feed | Implemented in development; final hosted acceptance pending |
| Shared group-order links and weather-based recommendations | Not claimed as completed |

## AI usage log

The project uses Gemini function calling and streaming through the official MCP Python SDK, FastAPI and server-side guardrails. Recorded evaluation model: Gemini 3.5 Flash-Lite. AI assistance was also used to draft, debug and review code and tests; the developer integrated and tested the application. No claim is made that the model is perfectly accurate. No real customer data is needed for evaluation.

## Tests and reproducible evaluation

From the activated project environment, with the server stopped for regression runs:

```cmd
python -u run_backend_regression.py
python -m unittest discover -s frontend_tests -v
node --test frontend_tests/*.mjs
python -m unittest discover -s evaluation_tests -v
python -u run_intent_evaluation.py --preflight
```

Use `python -u run_intent_evaluation.py --live` for an explicit live 40-intent run. This may incur API costs. See [EVALUATION.md](EVALUATION.md) for fixture isolation and cost arguments. Do not rerun merely to overwrite the original evidence. For public verification after hosting, use `python verify_public_release.py --base-url https://YOUR-ACTUAL-HOST` (replace the placeholder).

## Recorded M6 evaluation (historical baseline, 26 December 2026)

| Metric | Recorded result |
|---|---:|
| Original sample intents completed | 40/40 (minimum 25 met) |
| Automated PASS / FAIL / REVIEW | 19 / 0 / 21 |
| Automated task success | 47.5% |
| Detected constraint violations | 0 |
| Average tool calls | 2.55 |
| Average latency | 9,043.8 ms |
| Recorded input/output tokens including retries | 595,597 / 7,241 |
| Total attempts including retries | 69 |
| Actual provider charge | Not available |

Recorded-token estimate **if** applicable rates are USD 0.30/million input and USD 2.50/million output: USD 0.1967816 total, USD 0.00491954 per target case. These are conditional example rates from the earlier project review, not current verified account rates or a billing receipt. Cost may exclude failed requests, thinking, caching and provider adjustments. Verify actual account rates before claiming a measured cost.

Manual review of the baseline found task-quality shortcomings despite zero detected constraint violations. A separate six-case live retest yielded 3 PASS, 3 REVIEW, 0 FAIL and zero detected violations. The user subsequently supplied passing two-unit follow-up evidence for cases 8 and 22. These results are not combined with or substituted for the original automated score. `EVALUATION_BASELINE.json` records the historical aggregate without private trace data. See [EVALUATION.md](EVALUATION.md) and the manual review notes for methodology. Public MCP smoke and simulated order lifecycle verification have passed; the historical evaluation results above remain unchanged.

## Architecture and deployment

See [ARCHITECTURE.md](ARCHITECTURE.md), [DEPLOYMENT.md](DEPLOYMENT.md) and [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md). SQLite requires persistent disk; a single server process serves the browser and MCP endpoints. The public HTTPS URL has passed public MCP smoke and simulated order lifecycle verification. Do not publish until the release audit and public acceptance checks pass.
<!-- END_TWIGGY_RELEASE_SUPPLEMENT_20261227 -->

## Verified public deployment

- Live application: https://twiggy-genie-production-bbec8fcf.up.railway.app/ui
- Public MCP: https://twiggy-genie-production-bbec8fcf.up.railway.app/mcp
- Public HTTPS/MCP smoke: PASSED
- Eight required typed MCP tools: PASSED
- Simulated ordering, cancellation and all five delivery stages: PASSED
- Customer isolation and replay protection: PASSED
