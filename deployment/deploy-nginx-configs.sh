#!/usr/bin/env bash
# Deploy all nginx configs and snippets to the VPS.
# Run FROM the repo root: bash deployment/deploy-nginx-configs.sh
# Requires: $VPS_HOST set (default: root@187.77.30.206)
set -euo pipefail

VPS="${VPS_HOST:-root@187.77.30.206}"
REMOTE_SITES="/etc/nginx/sites-available"
REMOTE_SNIPPETS="/etc/nginx/snippets"
REMOTE_ENABLED="/etc/nginx/sites-enabled"

echo "==> Uploading nginx snippets"
scp deployment/nginx-snippets/authelia-location.conf \
    deployment/nginx-snippets/authelia-authrequest.conf \
    deployment/nginx-snippets/authelia-forward-auth.conf \
    "$VPS:$REMOTE_SNIPPETS/"

echo "==> Uploading nginx site configs"
scp deployment/authelia/auth.daveai.tech.nginx.conf \
    "$VPS:$REMOTE_SITES/auth.daveai.tech"

scp deployment/bolt.daveai.tech.nginx.conf \
    "$VPS:$REMOTE_SITES/bolt.daveai.tech"

scp deployment/daveai-portal/daveai.tech.nginx.conf \
    "$VPS:$REMOTE_SITES/daveai.tech"

for conf in \
    webui.daveai.tech \
    hermes.daveai.tech \
    hermes-webui.daveai.tech \
    voice.daveai.tech \
    openhands.daveai.tech \
    hermestv.daveai.tech \
    iptv.daveai.tech \
    iptv-restream.daveai.tech \
    hermes3d.daveai.tech; do
  scp "deployment/nginx-configs/${conf}.nginx.conf" "$VPS:$REMOTE_SITES/${conf}"
done

echo "==> Uploading placeholder configs"
scp deployment/nginx-configs/placeholders.nginx.conf \
    "$VPS:/tmp/placeholders.nginx.conf"

echo "==> Enabling all sites on VPS"
ssh "$VPS" bash <<'REMOTE'
set -euo pipefail
SITES_A=/etc/nginx/sites-available
SITES_E=/etc/nginx/sites-enabled

for site in \
  auth.daveai.tech \
  daveai.tech \
  bolt.daveai.tech \
  webui.daveai.tech \
  hermes.daveai.tech \
  hermes-webui.daveai.tech \
  voice.daveai.tech \
  openhands.daveai.tech \
  hermestv.daveai.tech \
  iptv.daveai.tech \
  iptv-restream.daveai.tech \
  hermes3d.daveai.tech; do
  ln -sf "$SITES_A/$site" "$SITES_E/$site" 2>/dev/null || true
  echo "  linked $site"
done

# Split placeholders into separate files
python3 - <<'PY'
import re, pathlib
content = pathlib.Path('/tmp/placeholders.nginx.conf').read_text()
blocks = re.split(r'(?=# ──)', content)
mappings = {
  'dev.daveai.tech': 'dev.daveai.tech',
  'diy.daveai.tech': 'diy.daveai.tech',
  'fleet.daveai.tech': 'fleet.daveai.tech',
  'staging.daveai.tech': 'staging.daveai.tech',
}
for block in blocks:
  for key, filename in mappings.items():
    if key in block and block.strip():
      path = f'/etc/nginx/sites-available/{filename}'
      pathlib.Path(path).write_text(block.strip() + '\n')
      symlink = f'/etc/nginx/sites-enabled/{filename}'
      pathlib.Path(symlink).unlink(missing_ok=True)
      pathlib.Path(symlink).symlink_to(path)
      print(f'  wrote {filename}')
      break
PY

nginx -t
echo "nginx syntax OK"
systemctl reload nginx
echo "nginx reloaded"
REMOTE

echo "DONE — all configs deployed and nginx reloaded"
