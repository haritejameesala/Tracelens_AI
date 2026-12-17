# Testing

## Local backend

```bash
docker compose up -d postgres
.venv/bin/alembic upgrade head
.venv/bin/python -m pytest backend/tests -q
.venv/bin/ruff check backend
.venv/bin/python -m compileall -q backend
```

## Frontend

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

The backend suite requires the PostgreSQL service configured in `backend/config.py`; it does not substitute SQLite. Provider-specific tests mock Hindsight/Groq so ordinary CI needs no cloud credentials. The optional live observability stack is separate and is not part of deterministic CI.
