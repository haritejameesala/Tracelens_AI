# Security and demo boundaries

- Never commit `.env`, API keys, passwords, database URLs containing credentials, or generated `.local/` secrets.
- Hindsight and Groq are opt-in. Provider failures remain visible; PostgreSQL is the durable outcome record and fallback. Do not represent local memory as cloud retrieval.
- The Arbiter alone produces the three remediation verdicts from accepted assumptions and current scoped evidence. A recalled memory or LLM response cannot authorize changes.
- Railway instructions configure deployment but do not indicate that this repository has been deployed from this environment. No production credentials are needed for CI.
