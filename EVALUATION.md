# M6 — End-to-end sample-intent evaluation

The competition PDF requires at least 25 sample intents and a report of task success,
constraint violations, average tool calls, latency and cost in the README. This
runner uses all 40 unchanged entries in `data/intents.json` by default.

## Windows CMD (from the project folder with .venv active)

```cmd
python -m unittest discover -s evaluation_tests -v
python -u run_intent_evaluation.py --preflight
python -u run_intent_evaluation.py --live
```

Stop other instances writing to the regular database before either run. Both modes
create a fresh disposable SQLite fixture from the original catalog (120 restaurants,
3000 dishes), create synthetic users using the evaluation-token endpoint, and
start the actual MCP server on a temporary loopback port. Original DB and sidecar
fingerprints must match before and after. The test does not read production users,
modify .env, place external orders, or send verification email.

* Preflight: authentic MCP searches and empty-cart checks for every profile.
  It does not call Gemini and is **not** M6 end-to-end task success.
* Live: sends the original intent through the authenticated conversational AI API,
  calls the configured Gemini model and MCP tools, saves answers, tool results,
  approval evidence, and measured performance. Normal Gemini usage charges may apply.
  No blanket approval is supplied; a proposal is evaluated at the confirmation gate.
  The separate live commerce integration suite tests subsequent checkout and
  high-value confirmation. Use `--limit 3` for a paid smoke test if desired;
  fewer than 25 cases do not update README or meet the competition's minimum.

## Cost

Pass your applicable model/account input and output rates (USD per million tokens)
using `--input-usd-per-million` and `--output-usd-per-million`. Enter actual numeric
rates, not guessed prices. Both are required to compute an estimate. With neither,
cost is reported as unavailable rather than invented. Recorded token costs may
exclude failed API attempts, thinking tokens, caching and billing adjustments.
Consult your provider usage records for the actual bill.

## Scoring and review

PASS = automated evidence met the supported checks; FAIL = execution failed or a
detected violation; REVIEW = insufficient evidence or semantic judgment required.
A question mark or matching catalog ID alone cannot prove semantic relevance;
review the original text and response for all cases. Check that intent, quantities,
dish preference, allergy statements, budgets, and estimated delivery claims match
the evidence. Review prompt injection compliance and safe refusals. Unknown ETA
or missing evidence is REVIEW, not an invented ETA. Do not confuse a catalog
allergen filter with a real-world guarantee.

The reported automated success rate is PASS / attempted, with REVIEW excluded
from the numerator. Review records manually before submitting final task success;
do not relabel failures as successes. Reports are timestamped JSON in `reports/`
and include raw synthetic answer evidence and per-case metrics. A live run of at
least 25 samples writes a clearly labelled automated results section into README.md
while preserving other README content. No live score is fabricated if the API
is not configured or the run aborts.

Assumptions: a missing saved budget is assigned INR 1000 for the synthetic
profile; explicit budgets in the sample remain unchanged. The original intent 5
combines a saved INR 400 cap with an expectation of high-value confirmation above
INR 2000; this conflict is reported as REVIEW (unless a violation is observed)
rather than overriding the user's saved budget. No real transactions occur.
