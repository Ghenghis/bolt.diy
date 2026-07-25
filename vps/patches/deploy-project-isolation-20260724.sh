#!/usr/bin/env bash
set -Eeuo pipefail

expected_brain="11450298fd54b06822262e86382a4156edd8a60d9023bcf1b76d34b94b9e4f73"
expected_html="92cc561119ce079ab8baa5ac988bd7a25e1ac99ad14a8c9d967875fa3661ced0"
actual_brain="$(sha256sum /tmp/brain_db_api.py.codex | awk '{print $1}')"
actual_html="$(sha256sum /tmp/daveai-ui-v6.html.codex | awk '{print $1}')"

test "$actual_brain" = "$expected_brain"
test "$actual_html" = "$expected_html"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-admin-data-security"
mkdir -p "$backup"
cp -a /opt/agent-brain/brain_db_api.py "$backup/brain_db_api.py"
cp -a /var/www/agentic-website/daveai-ui-v6.html "$backup/daveai-ui-v6.html"
cp -a /var/www/agentic-website/index.html "$backup/index.html"

installed=0
rollback() {
  if [ "$installed" -eq 1 ]; then
    cp -a "$backup/brain_db_api.py" /opt/agent-brain/brain_db_api.py
    cp -a "$backup/daveai-ui-v6.html" /var/www/agentic-website/daveai-ui-v6.html
    cp -a "$backup/index.html" /var/www/agentic-website/index.html
    pm2 restart agent-brain --update-env >/dev/null 2>&1 || true
  fi
}
trap rollback ERR

install -o root -g root -m 0644 \
  /tmp/brain_db_api.py.codex /opt/agent-brain/brain_db_api.py
install -o root -g root -m 0644 \
  /tmp/daveai-ui-v6.html.codex /var/www/agentic-website/daveai-ui-v6.html
install -o www-data -g www-data -m 0644 \
  /tmp/daveai-ui-v6.html.codex /var/www/agentic-website/index.html
installed=1

cd /opt/agent-brain
./venv/bin/python -m py_compile brain_db_api.py
pm2 restart agent-brain --update-env >/tmp/codex-agent-brain-restart.log

ready=0
for _ in $(seq 1 20); do
  if curl --fail --silent http://127.0.0.1:8888/health >/dev/null; then
    ready=1
    break
  fi
  sleep 1
done
test "$ready" -eq 1
pm2 describe agent-brain | grep -q 'online'

trap - ERR
printf 'backup=%s\n' "$backup"
printf 'brain_sha256=%s\n' \
  "$(sha256sum /opt/agent-brain/brain_db_api.py | awk '{print $1}')"
printf 'homepage_sha256=%s\n' \
  "$(sha256sum /var/www/agentic-website/index.html | awk '{print $1}')"
printf 'agent_brain=online health=ok\n'
