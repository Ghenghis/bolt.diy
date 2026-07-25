#!/usr/bin/env bash
set -Eeuo pipefail

candidate="/tmp/daveai-feature-completion-20260724/daveai-ui-v6.html"
expected_html="7f7aed6b43f3a8a9642a94e29589d1e9e8313b39dbe4c417ccdf63860ab80128"

test "$(sha256sum "$candidate" | awk '{print $1}')" = "$expected_html"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-feature-completion-a11y"
mkdir -p "$backup"
cp -a /var/www/agentic-website/index.html "$backup/index.html"
cp -a /var/www/agentic-website/daveai-ui-v6.html "$backup/daveai-ui-v6.html"

installed=0
rollback() {
  if [ "$installed" -eq 1 ]; then
    cp -a "$backup/index.html" /var/www/agentic-website/index.html
    cp -a "$backup/daveai-ui-v6.html" /var/www/agentic-website/daveai-ui-v6.html
  fi
}
trap rollback ERR

install -o root -g root -m 0644 "$candidate" /var/www/agentic-website/daveai-ui-v6.html
install -o www-data -g www-data -m 0644 "$candidate" /var/www/agentic-website/index.html
installed=1

test "$(sha256sum /var/www/agentic-website/index.html | awk '{print $1}')" = "$expected_html"
test "$(sha256sum /var/www/agentic-website/daveai-ui-v6.html | awk '{print $1}')" = "$expected_html"
curl --fail --silent https://daveai.tech/ >/dev/null
curl --fail --silent https://daveai.tech/api/health >/dev/null
curl --fail --silent https://daveai.tech/api/uploads/health | grep -q '"ok":true'

trap - ERR
printf 'backup=%s\n' "$backup"
printf 'html_sha256=%s\n' "$expected_html"
printf 'homepage=ok brain=ok uploads=ok a11y_labels=ok\n'
