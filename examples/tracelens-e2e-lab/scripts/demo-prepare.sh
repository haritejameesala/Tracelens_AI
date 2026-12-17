#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
LAB_ROOT="$(cd "$HERE/.." && pwd)"
REPO_ROOT="$(cd "$LAB_ROOT/../.." && pwd)"
if [[ "${APP_ENV:-development}" == "production" ]]; then
  echo "Refusing to seed the Lab while APP_ENV=production" >&2
  exit 2
fi
: "${TRACE_LENS_DEMO_PASSWORD:?Set TRACE_LENS_DEMO_PASSWORD to a unique local password (16+ chars)}"
export DATABASE_URL="${LAB_DATABASE_URL:-postgresql+psycopg://lab:local-lab-only@127.0.0.1:55433/lab}"
(cd "$LAB_ROOT" && docker compose up -d postgres)
cd "$REPO_ROOT"
.venv/bin/alembic upgrade head
PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" .venv/bin/python "$LAB_ROOT/scripts/demo_seed.py"
