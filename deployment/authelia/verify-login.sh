#!/usr/bin/env bash
# End-to-end SSO verification. Reads the admin password from the secret file
# (never printed) and exercises the real Authelia login flow, then confirms a
# protected subdomain grants access with the resulting session cookie.
set -euo pipefail

PASS="$(cat /opt/authelia/secrets/ADMIN_PASSWORD)"
JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT

echo "1) Unauthenticated bolt.daveai.tech (expect 302 -> auth portal)"
curl -s -o /dev/null -w '   HTTP=%{http_code}  ->  %{redirect_url}\n' https://bolt.daveai.tech/

echo "2) First-factor login as 'daveai' (expect 200)"
curl -s -c "$JAR" \
  -o /dev/null -w '   HTTP=%{http_code}\n' \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json' \
  -X POST "https://auth.daveai.tech/api/firstfactor" \
  --data "{\"username\":\"daveai\",\"password\":\"${PASS}\",\"keepMeLoggedIn\":true}"

echo "3) authz check with session cookie (expect 200 = authorized)"
curl -s -b "$JAR" -o /dev/null -w '   HTTP=%{http_code}\n' \
  "https://auth.daveai.tech/api/verify?rd=https://bolt.daveai.tech/"

echo "4) Access bolt.daveai.tech WITH session cookie (expect 200 = app loads)"
curl -s -b "$JAR" -o /dev/null -w '   HTTP=%{http_code}\n' https://bolt.daveai.tech/

echo "Done."
