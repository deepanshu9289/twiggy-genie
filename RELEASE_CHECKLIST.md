# Release checklist — India AI Open Round 2

Do not submit until the public HTTPS URL and the actual Git revision pass acceptance. Submission deadline from supplied PDF: 27 December 2026, 11:59 PM IST. Keep the live link available until 31 January 2027.

## 1. Freeze and verify the working Windows project

Stop Uvicorn before backend regression. Activate `.venv`. Run the backend regression, frontend Python tests, Node tests, and evaluation tests listed in README. Do not weaken assertions to make tests pass. Preserve original SQLite data. Report each real result. For Node on Windows, if the glob is not expanded by CMD, use `for %f in (frontend_tests\*.mjs) do node --test "%f"` and confirm every exit code; the package's explicit test list can also be used. Keep original 40-case evaluation and subsequent targeted tests separate. Calculate recorded-token cost only with applicable pricing; do not invent actual billing.

## 2. Inspect Git before any public push

```cmd
python release_audit.py --history
git status --short
git diff --check
git diff --cached --check
```

The audit is only a heuristic. Review historical secrets, tracked customer DBs, and personal screenshots/files locally. Rotate any exposed credentials and separately clean history using a reviewed plan. Do not use `git add .`; stage only intended source, tests, catalogue, and docs. Review the staged filename list and diff. Do not stage installer, copied source snapshots, local `.env`, database or raw reports. Confirm repository visibility and required commit dates on GitHub, then commit and push only the reviewed changes. Re-run audit on staged content before committing.

## 3. Production hosting (provider setup still required)

Choose an always-running Docker-capable host with writable persistent storage and HTTPS. Read DEPLOYMENT.md; configure a single worker, durable `/app/storage` (owned by UID 10001), `TWIGGY_DB_PATH=/app/storage/twiggy.db`, actual `TWIGGY_PUBLIC_BASE_URL=https://YOUR-ACTUAL-HOST`, Gemini and JWT credentials, SMTP sender credentials and `TWIGGY_EVAL_ENABLED=true` in the host's private environment settings. Do not upload local `.env` or customer data. Fresh JWT secret for hosting. Use the existing Dockerfile and `deployment_start.py` without a static-only hosting substitution. Inspect the build/start logs without revealing secrets. Confirm uptime and storage retention through Jan 31. A sleeping free web service or ephemeral filesystem is not sufficient evidence of this requirement. Actual host account and any cost need owner approval.

## 4. Public acceptance

Run `python verify_public_release.py --base-url https://YOUR-ACTUAL-HOST` with your actual public origin. This makes one synthetic evaluator account, checks authorized MCP and empty cart, and makes no orders or AI calls. Open `/ui` in incognito, register a synthetic reviewer account with an accessible email, validate email verification, login, password visibility, preferences, addresses, food photos, cart approval, checkout preview, order confirmation, tracking, cancellation, conversation rename/delete, delivery banner and voice talk mode. Test high-value confirmation, closed restaurant, dietary and allergy conflicts and prompt injection in separate synthetic accounts. Confirm external real MCP client access with the evaluation endpoint and server URL. Confirm persistent data survives a host restart. Record verified URLs and test evidence. Never use a real personal account for reviewer access.

## 5. Submit

- Public GitHub URL and verified working public HTTPS app URL.
- README setup, environment example, reviewer login instructions, feature status, AI usage log, honest evaluation results and cost estimate.
- ARCHITECTURE.md diagram, data model, trade-offs; exact required endpoints/tool names.
- Three-line submission summary (adapt only after the release is verified):
  1. Twiggy Genie is a personalized food-ordering assistant with a searchable 3,000-dish catalogue, preferences, safe cart and simulated delivery tracking.
  2. Built with FastAPI, SQLite, Gemini, authenticated Streamable HTTP MCP and an Ocean Teal web client, with server-side confirmation and constraint enforcement.
  3. Next: improve semantic intent accuracy and scale persistent storage, monitoring and integrations while preserving customer approval.

Current state: local functionality has been developed and user-reported manual checks completed; public host, reviewer login and release revision still require verification. Do not mark submission complete until the platform confirms it.
