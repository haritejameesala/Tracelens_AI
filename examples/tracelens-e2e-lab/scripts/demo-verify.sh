#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
LAB_ROOT="$(cd "$HERE/.." && pwd)"
REPO_ROOT="$(cd "$LAB_ROOT/../.." && pwd)"
if [[ "${APP_ENV:-development}" == "production" ]]; then
  echo "Refusing to verify the Lab while APP_ENV=production" >&2
  exit 2
fi
: "${TRACE_LENS_DEMO_PASSWORD:?Set TRACE_LENS_DEMO_PASSWORD used during Lab preparation}"
export DATABASE_URL="${LAB_DATABASE_URL:-postgresql+psycopg://lab:local-lab-only@127.0.0.1:55433/lab}"
export TRACE_LENS_API_URL="${TRACE_LENS_API_URL:-http://127.0.0.1:8002}"
mkdir -p "$LAB_ROOT/.local"
cd "$REPO_ROOT"
(
  cd "$LAB_ROOT"
  PYTHONPATH="$REPO_ROOT" DATABASE_URL="$DATABASE_URL" \
    "$REPO_ROOT/.venv/bin/uvicorn" backend.main:app --host 127.0.0.1 --port 8002 \
    >"$LAB_ROOT/.local/demo-api.log" 2>&1
) &
api_pid=$!
cleanup() { kill "$api_pid" 2>/dev/null || true; wait "$api_pid" 2>/dev/null || true; }
trap cleanup EXIT
ready=0
for _ in $(seq 1 30); do
  if curl --fail --silent "$TRACE_LENS_API_URL/api/v1/health" >/dev/null; then ready=1; break; fi
  sleep 1
done
if [[ "$ready" != 1 ]]; then
  echo "Lab API failed readiness; inspect the local ignored .local/demo-api.log." >&2
  exit 1
fi
PYTHONPATH="$LAB_ROOT/scripts" "$REPO_ROOT/.venv/bin/python" \
  "$LAB_ROOT/tests/demo_smoke.py"
