#!/usr/bin/env bash
set -euo pipefail
if [[ "${APP_ENV:-development}" == "production" ]]; then
  echo "Refusing to prepare demo while APP_ENV=production" >&2
  exit 2
fi
: "${TRACE_LENS_DEMO_PASSWORD:?Set TRACE_LENS_DEMO_PASSWORD to a unique local password (16+ chars)}"
docker compose up -d postgres
.venv/bin/alembic upgrade head
.venv/bin/python -m backend.demo_seed
