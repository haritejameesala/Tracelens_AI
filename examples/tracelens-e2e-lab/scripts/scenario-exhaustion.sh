#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
restore() { ORDERS_FAIL_MODE=false docker compose up -d --force-recreate orders-api >/dev/null; }
trap restore EXIT
ORDERS_FAIL_MODE=true docker compose up -d --force-recreate orders-api >/dev/null
for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8091/health >/dev/null; then break; fi
  sleep 1
done
status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -X POST http://127.0.0.1:8091/orders -H 'Content-Type: application/json' \
  -d '{"description":"synthetic exhaustion exercise"}')
if [[ "$status" != "503" ]]; then
  echo "Expected synthetic HTTP 503, got $status" >&2
  exit 1
fi
echo "Controlled synthetic connection-exhaustion response observed (HTTP 503)."
