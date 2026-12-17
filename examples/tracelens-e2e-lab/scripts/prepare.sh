#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${APP_ENV:-development}" == "production" ]]; then
  echo "Refusing to start the sample stack in production." >&2
  exit 2
fi
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created examples/tracelens-e2e-lab/.env; review the local-only values before continuing."
fi
docker compose up -d --build
