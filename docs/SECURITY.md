# Security and demo boundaries

- Never commit `.env`, API keys, passwords, database URLs containing credentials, or generated `.local/` secrets.
- Demo seed data is synthetic and local. `backend.demo_seed` refuses production; shell wrappers also guard `APP_ENV=production`. Synthetic evidence is never provider-authoritative telemetry.
- Hindsight and Groq are opt-in. Provider failures remain visible; PostgreSQL is the durable outcome record and fallback. Do not represent local memory as cloud retrieval.
- The Arbiter alone produces the three remediation verdicts from accepted assumptions and current scoped evidence. A recalled memory or LLM response cannot authorize changes.
- Railway instructions configure deployment but do not indicate that this repository has been deployed from this environment. No production credentials are needed for CI.
