#!/usr/bin/env bash
set -Eeuo pipefail

candidate="/tmp/daveai-feature-completion-20260724"
expected_brain_api="73fc25b93886bea8fee3c40df8c49947a08a7cde1cdaf1ca274d5333cb4bb7cb"
expected_db_api="3b3c24a6c70e309b9509065258899b1d802fef004ef582763df30502cadc8ff9"
expected_transcribe="02a1a789fccc3bee36997454d2eef97590311908afc637309d1a402974bb94bb"
expected_uploads="de3df805d4126770560965100c012bdc8271394a1292a1cab98698ced434266f"
expected_users="e413a0666804e3beda700f293d38a31ce645928f4fb22ae006b43e7bbd23e89c"
expected_html="7f7aed6b43f3a8a9642a94e29589d1e9e8313b39dbe4c417ccdf63860ab80128"

test "$(sha256sum "$candidate/brain_api.py" | awk '{print $1}')" = "$expected_brain_api"
test "$(sha256sum "$candidate/brain_db_api.py" | awk '{print $1}')" = "$expected_db_api"
test "$(sha256sum "$candidate/brain_transcribe_api.py" | awk '{print $1}')" = "$expected_transcribe"
test "$(sha256sum "$candidate/brain_uploads_api.py" | awk '{print $1}')" = "$expected_uploads"
test "$(sha256sum "$candidate/brain_users.py" | awk '{print $1}')" = "$expected_users"
test "$(sha256sum "$candidate/daveai-ui-v6.html" | awk '{print $1}')" = "$expected_html"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup="/opt/daveai/backups/${stamp}-feature-completion"
mkdir -p "$backup"
cp -a /opt/agent-brain/brain_api.py "$backup/brain_api.py"
cp -a /opt/agent-brain/brain_db_api.py "$backup/brain_db_api.py"
cp -a /opt/agent-brain/brain_uploads_api.py "$backup/brain_uploads_api.py"
cp -a /opt/agent-brain/brain_users.py "$backup/brain_users.py"
cp -a /var/www/agentic-website/index.html "$backup/index.html"
cp -a /var/www/agentic-website/daveai-ui-v6.html "$backup/daveai-ui-v6.html"

had_transcribe=0
if [ -f /opt/agent-brain/brain_transcribe_api.py ]; then
  had_transcribe=1
  cp -a /opt/agent-brain/brain_transcribe_api.py "$backup/brain_transcribe_api.py"
fi

installed=0
rollback() {
  if [ "$installed" -eq 1 ]; then
    cp -a "$backup/brain_api.py" /opt/agent-brain/brain_api.py
    cp -a "$backup/brain_db_api.py" /opt/agent-brain/brain_db_api.py
    cp -a "$backup/brain_uploads_api.py" /opt/agent-brain/brain_uploads_api.py
    cp -a "$backup/brain_users.py" /opt/agent-brain/brain_users.py
    cp -a "$backup/index.html" /var/www/agentic-website/index.html
    cp -a "$backup/daveai-ui-v6.html" /var/www/agentic-website/daveai-ui-v6.html
    if [ "$had_transcribe" -eq 1 ]; then
      cp -a "$backup/brain_transcribe_api.py" /opt/agent-brain/brain_transcribe_api.py
    else
      rm -f /opt/agent-brain/brain_transcribe_api.py
    fi
    pm2 reload agent-brain --update-env >/dev/null 2>&1 || true
  fi
}
trap rollback ERR

install -o root -g root -m 0644 "$candidate/brain_api.py" /opt/agent-brain/brain_api.py
install -o root -g root -m 0644 "$candidate/brain_db_api.py" /opt/agent-brain/brain_db_api.py
install -o root -g root -m 0644 "$candidate/brain_transcribe_api.py" /opt/agent-brain/brain_transcribe_api.py
install -o root -g root -m 0644 "$candidate/brain_uploads_api.py" /opt/agent-brain/brain_uploads_api.py
install -o root -g root -m 0644 "$candidate/brain_users.py" /opt/agent-brain/brain_users.py
install -o root -g root -m 0644 "$candidate/daveai-ui-v6.html" /var/www/agentic-website/daveai-ui-v6.html
install -o www-data -g www-data -m 0644 "$candidate/daveai-ui-v6.html" /var/www/agentic-website/index.html
installed=1

/opt/agent-brain/venv/bin/python -m py_compile \
  /opt/agent-brain/brain_api.py \
  /opt/agent-brain/brain_db_api.py \
  /opt/agent-brain/brain_transcribe_api.py \
  /opt/agent-brain/brain_uploads_api.py \
  /opt/agent-brain/brain_users.py

cd /opt/agent-brain
PYTHONPATH=/opt/agent-brain /opt/agent-brain/venv/bin/python - <<'PY'
import brain_api
paths = {route.path for route in brain_api.app.routes}
required = {
    "/db/projects/{project_id}",
    "/transcribe",
    "/uploads/health",
    "/uploads/image",
}
missing = required - paths
if missing:
    raise SystemExit(f"missing routes: {sorted(missing)}")
PY

pm2 reload agent-brain --update-env >/dev/null

healthy=0
for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:8888/health >/dev/null; then
    healthy=1
    break
  fi
  sleep 1
done
test "$healthy" -eq 1

curl --fail --silent https://daveai.tech/api/uploads/health | grep -q '"ok":true'
test "$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -X DELETE https://daveai.tech/api/db/projects/2147483647)" = "401"
test "$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -F 'audio=@/etc/hostname;type=audio/webm' https://daveai.tech/api/transcribe)" = "401"
test "$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -F 'file=@/etc/hostname;type=image/png' https://daveai.tech/api/uploads/image)" = "401"
test "$(sha256sum /var/www/agentic-website/index.html | awk '{print $1}')" = "$expected_html"
test "$(sha256sum /var/www/agentic-website/daveai-ui-v6.html | awk '{print $1}')" = "$expected_html"
curl --fail --silent https://daveai.tech/ >/dev/null

trap - ERR
printf 'backup=%s\n' "$backup"
printf 'html_sha256=%s\n' "$expected_html"
printf 'brain=ok uploads=ok transcribe=auth project_delete=auth homepage=ok\n'
