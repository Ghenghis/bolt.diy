#!/usr/bin/env bash
set -Eeuo pipefail

candidate="/tmp/daveai-ui-v6-canonical-20260724.html"
expected_html="8600dc7870ff9f05b78872a9c0b4096b2b0c655732122eba5b25df4262f700ec"

test "$(sha256sum "$candidate" | awk '{print $1}')" = "$expected_html"
grep -q "document.body.setAttribute('data-mode', selectedMode)" "$candidate"
grep -q 'aria-disabled="true" title="Admin role required"' "$candidate"
grep -q '#fp-sites .site-badge\[style\*="#b2bec3"\]' "$candidate"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-canonical-state-contrast"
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
curl --fail --silent https://api.daveai.tech/health | grep -q '"tools":120'

trap - ERR
printf 'backup=%s\n' "$backup"
printf 'html_sha256=%s\n' "$expected_html"
printf 'homepage=ok brain=ok state_sync=ok status_contrast=ok\n'
