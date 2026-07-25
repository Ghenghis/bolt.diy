#!/usr/bin/env bash
# Authelia SSO deploy script — idempotent, runs ON the VPS.
# - Generates secrets only if missing
# - Hashes the admin password from secrets/ADMIN_PASSWORD (never echoed)
# - Starts containers and waits for a real health check
set -euo pipefail

AUTHELIA_DIR="/opt/authelia"
IMAGE="authelia/authelia:4.38"

cd "$AUTHELIA_DIR"

# Pick the available compose command (v2 plugin or legacy binary)
if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
else
  echo "ERROR: neither 'docker compose' nor 'docker-compose' is available" >&2
  exit 1
fi

echo "==> [1/5] Ensuring directories"
mkdir -p config secrets data logs redis-data
chmod 700 secrets

echo "==> [2/5] Ensuring secrets (generated once, reused on re-runs)"
for s in JWT_SECRET SESSION_SECRET STORAGE_ENCRYPTION_KEY REDIS_PASSWORD; do
  if [[ ! -s "secrets/$s" ]]; then
    openssl rand -base64 48 | tr -d '\n' > "secrets/$s"
    echo "    generated secrets/$s"
  else
    echo "    keeping  secrets/$s"
  fi
done
chmod 600 secrets/* 2>/dev/null || true

echo "==> [3/5] Building user database"
if [[ -s secrets/ADMIN_PASSWORD ]]; then
  PLAIN="$(cat secrets/ADMIN_PASSWORD)"
  HASH="$(docker run --rm "$IMAGE" authelia crypto hash generate argon2 --password "$PLAIN" | sed -n 's/^Digest: //p')"
  if [[ -z "$HASH" ]]; then
    echo "ERROR: failed to hash admin password" >&2
    exit 1
  fi
  cat > config/users_database.yml <<EOF
---
users:
  daveai:
    disabled: false
    displayname: 'DaveAI Admin'
    password: '$HASH'
    email: 'admin@daveai.tech'
    groups:
      - 'admins'
      - 'users'
...
EOF
  chmod 600 config/users_database.yml
  echo "    users_database.yml written (user: daveai)"
elif [[ -s config/users_database.yml ]]; then
  echo "    secrets/ADMIN_PASSWORD absent — keeping existing users_database.yml"
else
  echo "ERROR: no secrets/ADMIN_PASSWORD and no existing users_database.yml" >&2
  exit 1
fi

echo "==> [4/5] (Re)starting containers"
$DC down --remove-orphans 2>/dev/null || true
$DC up -d

echo "==> [5/5] Waiting for Authelia health (max 60s)"
for i in $(seq 1 30); do
  code="$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:9091/api/health || true)"
  if [[ "$code" == "200" ]]; then
    echo "    Authelia is HEALTHY (HTTP 200)"
    echo "DONE"
    exit 0
  fi
  sleep 2
done

echo "ERROR: Authelia did not become healthy in time" >&2
echo "----- last 40 log lines -----" >&2
docker logs authelia --tail 40 2>&1 | sed 's/\\n/\n/g' >&2
exit 1
