# Lab security boundary

- Synthetic-only local fixture; never point it at production databases or telemetry endpoints.
- `.env` is local and ignored by Git. `.env.example` contains sample-only development defaults, not deployable credentials.
- Compose binds exposed ports to loopback. PgBouncer uses trust auth and is suitable only for this isolated local bridge.
- Do not include tokens in shell history, logs, reports, screenshots, or issue attachments.
- The authenticated TraceLens API enforces project membership. Hindsight project banks prevent cross-project retrieval; legacy organization banks are not shared into the Lab.
- Sample OTLP/evidence is synthetic/untrusted and cannot support authoritative Arbiter conclusions. Never bypass trusted provider ingestion.
- No automatic cleanup of persistent local data is performed by prepare/test scripts.
