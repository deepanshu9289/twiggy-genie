# Public deployment checklist
The competition requires a working public HTTPS solution through 31 January 2027 and a public repository, with no secrets in source or Git history. The user must choose and configure a service offering persistent disk and an always-running process. A free service that sleeps or loses disk data is not guaranteed suitable.
## Container configuration
- Build using the included Dockerfile. Start command is `python deployment_start.py`.
- Provide a **writable persistent disk** at /app/storage (UID 10001); configure TWIGGY_DB_PATH=/app/storage/twiggy.db. Seed data is shipped from data/*.json, not a local customer DB.
- Set TWIGGY_PUBLIC_BASE_URL to the actual public HTTPS origin (no /ui or /mcp suffix), PORT if supplied by host, new JWT_SECRET_KEY, GEMINI_API_KEY, AI_PROVIDER=gemini, AI_MODEL=gemini-3.5-flash-lite, TWIGGY_EVAL_ENABLED=true and SMTP credentials. Use a fresh JWT secret; do not copy local user data or keys into the image.
- Keep one process and replica. Check host HTTPS, streaming HTTP/SSE support, outbound Gemini and SMTP, persistence after restart, and ability to stay up through deadline.
- Confirm /health returns 120 restaurants and 3000 dishes; open /ui in an incognito browser. Verify email registration/login, profile, catalog, streaming chat, approvals, two-stage high-value confirmation, order tracking/cancellation simulation, and external MCP bearer client access. See README for the test token contract.
- Configure a durable, nonexpired hosting plan and monitor the public link. Do not submit until the actual public URL has been tested. Container build, provider deployment and live public acceptance remain to be performed.
