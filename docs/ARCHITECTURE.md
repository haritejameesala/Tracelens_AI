# Architecture

TraceLens is a Python/FastAPI service backed by PostgreSQL, SQLAlchemy and Alembic, with a React/TypeScript/Vite client. LangGraph coordinates incident evidence collection, advisory hypothesis generation, historical experience recall and deterministic verification. The Arbiter evaluates accepted operational assumptions against temporally reconstructed architecture and authoritative evidence; LLMs and Hindsight never authorize remediation.

```mermaid
flowchart LR
  UI[React workspace] --> API[FastAPI]
  API --> PG[(PostgreSQL: incidents, evidence, architecture, reports)]
  API --> LG[LangGraph investigation]
  LG --> HC[Hindsight: advisory experience recall]
  LG --> AR[Deterministic Arbiter]
  AR --> PG
  LG --> PG
  OT[OTel / Prometheus / Tempo / Loki] --> API
```

PostgreSQL is the durable source of confirmed outcomes, accepted assumptions, evidence provenance and persisted reports. Hindsight is an external recall aid; local full-text PostgreSQL recall remains available without Hindsight credentials. Provider-backed telemetry and synthetic fixtures are explicitly distinguished.

Entrypoints: `backend/api.py`, `backend/services/investigation.py`, `backend/services/verifier.py`, `frontend/src/components/BackendWorkspace.tsx`. Database evolution lives in `migrations/versions/`.
