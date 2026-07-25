#!/usr/bin/env bash
set -Eeuo pipefail

expected_html="b36a5a96698120f95f70e5a34a80d0379a9d5cd11d058de1e4401c87d0a73967"
actual_html="$(sha256sum /tmp/daveai-ui-v6.html.codex | awk '{print $1}')"
test "$actual_html" = "$expected_html"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-feature-wiring"
mkdir -p "$backup"
cp -a /var/www/agentic-website/daveai-ui-v6.html "$backup/daveai-ui-v6.html"
cp -a /var/www/agentic-website/index.html "$backup/index.html"

installed=0
rollback() {
  if [ "$installed" -eq 1 ]; then
    cp -a "$backup/daveai-ui-v6.html" /var/www/agentic-website/daveai-ui-v6.html
    cp -a "$backup/index.html" /var/www/agentic-website/index.html
  fi
}
trap rollback ERR

install -o root -g root -m 0644 \
  /tmp/daveai-ui-v6.html.codex /var/www/agentic-website/daveai-ui-v6.html
install -o www-data -g www-data -m 0644 \
  /tmp/daveai-ui-v6.html.codex /var/www/agentic-website/index.html
installed=1

grep -q 'id="daveai-e2e-wiring-fixes"' /var/www/agentic-website/index.html
grep -q 'function renderCoderActivity()' /var/www/agentic-website/index.html
grep -q 'function prepareModePrompt(mode)' /var/www/agentic-website/index.html
test "$(sha256sum /var/www/agentic-website/index.html | awk '{print $1}')" = "$expected_html"
curl --fail --silent --show-error https://daveai.tech/ >/dev/null
curl --fail --silent --show-error https://daveai.tech/api/health >/dev/null

trap - ERR
printf 'backup=%s\n' "$backup"
printf 'homepage_sha256=%s\n' \
  "$(sha256sum /var/www/agentic-website/index.html | awk '{print $1}')"
printf 'homepage=ok api_health=ok\n'
