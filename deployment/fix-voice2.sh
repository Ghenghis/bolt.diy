#!/usr/bin/env bash
set -euo pipefail

VOICE_CONF="/etc/nginx/sites-enabled/voice.daveai.tech"

echo "==> Remove .bak files from sites-enabled (they break nginx -t)"
find /etc/nginx/sites-enabled/ -name "*.bak*" -exec rm -f {} \;
echo "    Done"

echo ""
echo "==> Re-apply fix: remove rewrite lines from voice config"
python3 - <<'PYEOF'
import re

with open('/etc/nginx/sites-enabled/voice.daveai.tech', 'r') as f:
    conf = f.read()

# Remove lines containing the bad rewrite
lines = conf.split('\n')
fixed = [l for l in lines if 'rewrite ^/api/' not in l]
conf_fixed = '\n'.join(fixed)

with open('/etc/nginx/sites-enabled/voice.daveai.tech', 'w') as f:
    f.write(conf_fixed)

changed = conf != conf_fixed
print(f"    Rewrites removed: {changed}")
print(f"    Lines before: {len(lines)}, after: {len(fixed)}")
PYEOF

echo ""
echo "==> Test nginx"
nginx -t 2>&1 | grep -v "^2026\|warn"
nginx -s reload && echo "    NGINX reloaded OK"

echo ""
echo "=== Verify voice endpoints ==="
sleep 1
curl -sk --max-time 8 https://voice.daveai.tech/api/voices -o /dev/null -w "voice /api/voices: HTTP %{http_code}\n"
curl -sk --max-time 5 https://voice.daveai.tech/api/tts/health -w "voice /api/tts/health: HTTP %{http_code}\n" -o /dev/null
curl -sk --max-time 5 "https://voice.daveai.tech/api/tts" -X POST \
  -H "Content-Type: application/json" -d '{"text":"hello","voice_id":"af_heart"}' \
  -o /dev/null -w "voice POST /api/tts: HTTP %{http_code}\n"

echo ""
echo "=== IPTV PlaylistService routes ==="
docker exec iptv-restream-iptv_restream_backend-1 \
  grep -n "router\.\|app\.\|\.get\|\.post\|route\|playlist\|m3u" \
  /app/services/PlaylistService.js 2>/dev/null | head -30

echo ""
echo "=== IPTV router files ==="
docker exec iptv-restream-iptv_restream_backend-1 \
  find /app -name "*.js" -path "*/routes/*" -not -path "*/node_modules/*" 2>/dev/null | head -10
