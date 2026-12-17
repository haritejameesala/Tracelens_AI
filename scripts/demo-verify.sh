#!/usr/bin/env bash
set -euo pipefail
if [[ "${APP_ENV:-development}" == "production" ]]; then
  echo "Refusing to verify demo while APP_ENV=production" >&2
  exit 2
fi
: "${TRACE_LENS_DEMO_PASSWORD:?Set TRACE_LENS_DEMO_PASSWORD used during demo preparation}"
.venv/bin/python -m backend.demo_smoke
