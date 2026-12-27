#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -e .env ]; then
  umask 077
  for key in DB_ADMIN_KEY API_DB_KEY WORKER_DB_KEY REDIS_PASSWORD JWT_SECRET MFA_KEY WEBHOOK_SECRET; do
    printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
  done > .env
fi
if [ "${1:-}" = "--init-only" ]; then exit 0; fi
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 240
docker compose exec -T api python -m tools.live
