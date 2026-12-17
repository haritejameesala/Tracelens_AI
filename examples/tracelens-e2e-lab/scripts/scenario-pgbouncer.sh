#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
pooler_url=$(docker compose config --format json | python3 -c \
  'import json,sys; print(json.load(sys.stdin)["services"]["orders-api"]["environment"]["POOLER_DATABASE_URL"])')
LAB_ORDERS_DATABASE_URL="$pooler_url" \
  docker compose up -d --force-recreate orders-api
for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8091/ready >/dev/null; then
    echo "Orders API is ready through PgBouncer; Legacy Worker remains on direct PostgreSQL."
    exit 0
  fi
  sleep 1
done
echo "Orders API did not become ready through PgBouncer; inspect docker compose logs." >&2
exit 1
