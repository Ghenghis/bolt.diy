#!/usr/bin/env bash
set -euo pipefail

echo "=== edge-tts direct calls (bypass nginx rewrite) ==="
curl -s --max-time 5 http://127.0.0.1:5050/api/voices -o /dev/null -w "5050/api/voices: HTTP %{http_code}\n"
curl -s --max-time 5 http://127.0.0.1:5050/api/tts/health -o /dev/null -w "5050/api/tts/health: HTTP %{http_code}\n"
curl -s --max-time 5 http://127.0.0.1:5050/voices -o /dev/null -w "5050/voices (no prefix): HTTP %{http_code}\n"
curl -s --max-time 5 http://127.0.0.1:5050/health -o /dev/null -w "5050/health: HTTP %{http_code}\n"

echo ""
echo "=== iptv backend routes (port 5000 inside container) ==="
BACKEND_IP=$(docker inspect iptv-restream-iptv_restream_backend-1 \
  --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' 2>/dev/null | head -1)
echo "Backend container IP: $BACKEND_IP"

curl -s --max-time 5 "http://${BACKEND_IP}:5000/" -o /dev/null -w "5000/: HTTP %{http_code}\n" 2>/dev/null || echo "5000/: unreachable"
curl -s --max-time 5 "http://${BACKEND_IP}:5000/api/playlist" -o /dev/null -w "5000/api/playlist: HTTP %{http_code}\n" 2>/dev/null || echo "unreachable"
curl -s --max-time 5 "http://${BACKEND_IP}:5000/api/channels" -o /dev/null -w "5000/api/channels: HTTP %{http_code}\n" 2>/dev/null || echo "unreachable"
curl -s --max-time 5 "http://${BACKEND_IP}:5000/playlist" -o /dev/null -w "5000/playlist: HTTP %{http_code}\n" 2>/dev/null || echo "unreachable"

echo ""
echo "=== iptv backend source (routes) ==="
docker exec iptv-restream-iptv_restream_backend-1 \
  sh -c 'grep -rn "router\.\|app\.\(get\|post\)" /app/src 2>/dev/null | grep -v "node_modules" | head -40' 2>/dev/null \
  || docker exec iptv-restream-iptv_restream_backend-1 \
     sh -c 'find /app -name "*.js" -not -path "*/node_modules/*" | xargs grep -lE "playlist|channel" 2>/dev/null | head -5' 2>/dev/null \
  || echo "Could not inspect backend source"

echo ""
echo "=== voice nginx config — the rewrite rule ==="
grep -n "rewrite\|proxy_pass\|voices\|tts\|location" /etc/nginx/sites-enabled/voice.daveai.tech | head -30

echo ""
echo "=== what voice /api/voices returns via nginx now ==="
curl -sv --max-time 8 https://voice.daveai.tech/api/voices 2>&1 | grep -E "< HTTP|location:|detail|Not Found" | head -10
