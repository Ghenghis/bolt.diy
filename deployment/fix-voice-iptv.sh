#!/usr/bin/env bash
# fix-voice-iptv.sh — Fix voice /api/ rewrite bug + audit iptv playlist route
set -euo pipefail

VOICE_CONF="/etc/nginx/sites-enabled/voice.daveai.tech"

echo "==> [1/3] Backup voice nginx config"
cp "$VOICE_CONF" "${VOICE_CONF}.bak.$(date +%Y%m%d-%H%M%S)"
echo "    Backed up"

echo ""
echo "==> [2/3] Fix voice nginx — remove incorrect rewrite (backend uses /api/ prefix)"
# The rewrite strips /api/ but the backend (edge-tts-server.py) uses /api/voices, /api/tts etc.
# Fix: remove the rewrite lines, pass /api/* directly to upstream.
python3 - <<'PYEOF'
import re

with open('/etc/nginx/sites-enabled/voice.daveai.tech', 'r') as f:
    conf = f.read()

# Remove the two rewrite lines that strip /api/
# "rewrite ^/api/(.*) /$1 break;" — this is the bug
conf_fixed = re.sub(r'\s+rewrite \^/api/\(\.\*\) /\$1 break;\n', '\n', conf)

with open('/etc/nginx/sites-enabled/voice.daveai.tech', 'w') as f:
    f.write(conf_fixed)

print("    Rewrite lines removed")
PYEOF

echo ""
echo "==> [3/3] Test and reload nginx"
nginx -t && nginx -s reload && echo "    NGINX OK"

echo ""
echo "=== Verify voice endpoints ==="
sleep 1
curl -sk --max-time 8 https://voice.daveai.tech/api/voices -o /dev/null -w "voice /api/voices: HTTP %{http_code}\n"
curl -sk --max-time 5 https://voice.daveai.tech/api/tts/health -o /dev/null -w "voice /api/tts/health: HTTP %{http_code}\n"
curl -sk --max-time 5 https://voice.daveai.tech/api/edge-tts/health -o /dev/null -w "voice /api/edge-tts/health: HTTP %{http_code}\n"

echo ""
echo "=== IPTV — inspect backend playlist routes ==="
BACKEND_IP=$(docker inspect iptv-restream-iptv_restream_backend-1 \
  --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' 2>/dev/null | head -1)

# Try common playlist route patterns
for path in "/api/playlist" "/api/m3u" "/api/stream" "/api/playlist.m3u" "/playlist.m3u" "/m3u" "/api/channels" "/api/streams"; do
  code=$(curl -s --max-time 3 "http://${BACKEND_IP}:5000${path}" -o /dev/null -w "%{http_code}" 2>/dev/null)
  echo "  5000${path}: HTTP ${code}"
done

echo ""
echo "=== IPTV backend express routes from source ==="
docker exec iptv-restream-iptv_restream_backend-1 \
  find /app -name "*.js" -not -path "*/node_modules/*" -exec grep -lE "router|playlist|m3u|channel|stream" {} \; 2>/dev/null | head -10
