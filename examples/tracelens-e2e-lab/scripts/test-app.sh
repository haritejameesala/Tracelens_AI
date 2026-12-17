#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for _ in $(seq 1 40); do
  if curl --fail --silent http://127.0.0.1:8091/ready >/dev/null; then break; fi
  sleep 2
done
curl --fail --silent http://127.0.0.1:8091/health
curl --fail --silent -X POST http://127.0.0.1:8091/orders \
  -H 'Content-Type: application/json' -d '{"description":"synthetic acceptance-test order"}'
echo
docker compose logs --since=2m legacy-worker | tail -20
