# Railway Free deployment (Step 23)

Railway Free advertises a $5 monthly usage allowance, 512 MB maximum RAM, one 0.5 GB persistent volume and a public HTTPS domain. Service sleeps when idle and can stop if credits are exhausted. Do not claim continuous availability through Jan 31 until real tests are completed. SMTP is blocked on Free; the added optional Brevo HTTPS transport preserves verification without changing the existing SMTP default. Brevo Free offers 300 sends/day; confirm sender approval and real inbox delivery. Both plans may impose activation and usage restrictions. Gemini usage remains separate; avoid paid upgrades without authorization.

## 1. Prepare local project

Run the final release audit and reviewed Git commit/push first. Run this installer's new offline tests with `python -m unittest discover -s evaluation_tests -p test_brevo_transport.py -v` and existing `python -m unittest test_email_registration -v`. Re-run backend regression. Never upload the local .env or customer database. Push source, dataset JSON/CSV, Dockerfile, railway_entrypoint.py, application and test files after review.

## 2. Create Railway service

Sign up at https://railway.com/ using GitHub. Select Free, or the no-charge trial if offered. Check quota and plan in Billing. Do not add payment or upgrade. New Project -> Deploy from GitHub repo -> deepanshu9289/twiggy-genie, main. Point to root Dockerfile. In the project canvas add a Volume to this service, mount `/app/storage` (0.5 GB). Set one service/replica. Generate the public domain under Settings -> Networking. Enable `/health` as healthcheck. This app cannot start successfully until the volume, origin and environment are configured; configure before redeploying. Do not add a separate Postgres service or change the database URL. The `railway_entrypoint.py` checks the mount and drops privileges before running the existing startup. Docker build remains unverified on Railway.

## 3. Set service variables (not GitHub, not chat)

- PORT=8000
- TWIGGY_DB_PATH=/app/storage/twiggy.db
- TWIGGY_PUBLIC_BASE_URL=https://YOUR-ACTUAL-RAILWAY-DOMAIN (no /ui or /mcp)
- RAILWAY_RUN_UID=0 (only initializes volume ownership; entrypoint switches to UID 10001 before serving)
- JWT_SECRET_KEY=FRESH_RANDOM_SECRET (generate locally `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- JWT_ALGORITHM=HS256
- ACCESS_TOKEN_EXPIRE_MINUTES=60
- MCP_TOKEN_EXPIRE_MINUTES=60
- TWIGGY_EVAL_ENABLED=true
- AI_PROVIDER=gemini
- AI_MODEL=gemini-3.5-flash-lite (or already tested configured model)
- GEMINI_API_KEY=YOUR_PRIVATE_KEY
- TWIGGY_EMAIL_PROVIDER=brevo
- TWIGGY_BREVO_API_KEY=YOUR_BREVO_API_KEY
- TWIGGY_BREVO_FROM=YOUR_VERIFIED_SENDER_EMAIL

No placeholder belongs in the actual credential field. Never paste secrets in chat. Use the actual domain shown by Railway. Keep `.env` local intact. If the provider limits free registration or outbound network, stop and report rather than disabling safeguards.

## 4. Brevo free transactional mail

Sign up at https://www.brevo.com/ and choose Free. Finish verification, add a sender email you own and verify the sender. Under SMTP & API generate a private API key. Brevo may replace free-email sender addresses with its authenticated sender; delivery must be verified rather than assumed. Use the credentials in Railway's private service variables. Receiving customers enter their own email; they do not require an app password or provider account. Do not enable fake codes or skip real verification. Brevo acceptance is not proof of inbox delivery; test registration by actual inbox and review Brevo transactional logs. Respect provider sending limits and privacy rules.

## 5. Verify after redeploy

Open generated public origin `/health` and `/ui`, then from local project run `python verify_public_release.py --base-url https://YOUR-ACTUAL-RAILWAY-DOMAIN`. Check actual sign-up inbox, login, Gemini streaming, cart, checkout, tracking, cancellation, customer isolation and DB persistence after restart. Monitor Railway's remaining free credits and uptime. If credits run out or service can't handle required traffic, a different approved host is necessary. No anti-sleep traffic tricks or paid upgrade without approval.

Provider docs: https://docs.railway.com/pricing/free-plan ; https://docs.railway.com/networking/outbound-networking ; https://docs.railway.com/volumes/reference ; https://developers.brevo.com/docs/send-a-transactional-email
