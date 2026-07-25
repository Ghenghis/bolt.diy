#!/usr/bin/env bash
# setup-openhands.sh — Configure and start OpenHands web GUI on port 3333
# Uses local LiteLLM proxy (127.0.0.1:4000) — no new secrets needed.
# Safe to re-run (idempotent).
set -euo pipefail

OH_PORT=3333
OH_HOST="127.0.0.1"
SETTINGS_DIR="$HOME/.openhands"
SETTINGS_FILE="$SETTINGS_DIR/settings.json"
NGINX_AVAIL="/etc/nginx/sites-available/openhands.daveai.tech"
NGINX_ENABLED="/etc/nginx/sites-enabled/openhands.daveai.tech"
PM2_NAME="openhands-web"

echo "==> [1/5] Create ~/.openhands/settings.json (LiteLLM proxy, deepseek-chat model)"
mkdir -p "$SETTINGS_DIR"
cat > "$SETTINGS_FILE" <<'EOF'
{
  "llm": {
    "provider": "openai",
    "model": "openai/deepseek-chat",
    "base_url": "http://127.0.0.1:4000",
    "api_key": "litellm-local",
    "temperature": 0.0,
    "max_tokens": 8192
  },
  "agent": {
    "name": "CodeActAgent"
  },
  "sandbox": {
    "timeout": 120
  }
}
EOF
echo "    Written: $SETTINGS_FILE"

echo ""
echo "==> [2/5] Test LiteLLM proxy is reachable"
if curl -sf --max-time 5 "http://127.0.0.1:4000/models" -o /dev/null; then
  echo "    LiteLLM OK"
else
  echo "    WARNING: LiteLLM not responding on :4000 — check 'pm2 logs litellm' or systemd" >&2
fi

echo ""
echo "==> [3/5] Start openhands web via PM2 (or restart if already running)"
if command -v pm2 &>/dev/null; then
  if pm2 describe "$PM2_NAME" &>/dev/null; then
    pm2 restart "$PM2_NAME"
    echo "    Restarted PM2 process: $PM2_NAME"
  else
    pm2 start openhands \
      --name "$PM2_NAME" \
      --interpreter none \
      -- web --host "$OH_HOST" --port "$OH_PORT"
    pm2 save
    echo "    Started PM2 process: $PM2_NAME"
  fi
  pm2 list | grep openhands || true
else
  echo "    PM2 not found — trying nohup fallback"
  pkill -f "openhands web" 2>/dev/null || true
  nohup openhands web --host "$OH_HOST" --port "$OH_PORT" \
    > /var/log/openhands-web.log 2>&1 &
  echo "    PID $! — logs at /var/log/openhands-web.log"
fi

echo ""
echo "==> [4/5] Write Nginx config for openhands.daveai.tech → :$OH_PORT"
cat > "$NGINX_AVAIL" <<'NGINX'
server {
    listen 80;
    server_name openhands.daveai.tech;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name openhands.daveai.tech;

    ssl_certificate     /etc/nginx/ssl/daveai.tech/cloudflare-origin.pem;
    ssl_certificate_key /etc/nginx/ssl/daveai.tech/cloudflare-origin.key;

    include /etc/nginx/snippets/ssl-params.conf 2>/dev/null || true;

    location / {
        proxy_pass         http://127.0.0.1:3333;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade $http_upgrade;
        proxy_set_header   Connection "upgrade";
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
NGINX
echo "    Written: $NGINX_AVAIL"

# Enable if not already linked
if [ ! -L "$NGINX_ENABLED" ]; then
  ln -sf "$NGINX_AVAIL" "$NGINX_ENABLED"
  echo "    Symlinked to sites-enabled"
else
  echo "    Already in sites-enabled"
fi

echo ""
echo "==> [5/5] Test & reload Nginx"
nginx -t && nginx -s reload
echo "    Nginx reloaded"

echo ""
echo "==================================================================="
echo "  OpenHands Web GUI: https://openhands.daveai.tech"
echo "  Local:             http://127.0.0.1:3333"
echo "  LLM:               LiteLLM proxy -> deepseek-chat"
echo "  PM2:               pm2 logs $PM2_NAME"
echo "==================================================================="
