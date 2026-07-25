#!/usr/bin/env bash
# test-endpoints.sh — Prove remaining endpoints with correct payloads
set -euo pipefail

echo "=== [1] Voice TTS — POST /api/tts with valid payload ==="
curl -sk --max-time 15 \
  -X POST https://voice.daveai.tech/api/tts \
  -H "Content-Type: application/json" \
  -d '{"text":"Hello from DaveAI","voice_id":"bf_alice"}' \
  -o /tmp/tts-test.mp3 \
  -w "HTTP %{http_code} | size_download=%{size_download} | content_type=%{content_type}\n"
# Check if we got audio bytes
if [ -s /tmp/tts-test.mp3 ]; then
  echo "  Audio file size: $(wc -c < /tmp/tts-test.mp3) bytes"
  file /tmp/tts-test.mp3 | head -1
else
  echo "  WARNING: Output file empty or missing"
  cat /tmp/tts-test.mp3 2>/dev/null || true
fi

echo ""
echo "=== [2] Voice TTS — POST /api/edge-tts (alternative) ==="
curl -sk --max-time 15 \
  -X POST https://voice.daveai.tech/api/edge-tts \
  -H "Content-Type: application/json" \
  -d '{"text":"Hello from DaveAI","voice":"en-GB-MaisieNeural"}' \
  -o /tmp/tts-test2.mp3 \
  -w "HTTP %{http_code} | size=%{size_download}\n"
[ -s /tmp/tts-test2.mp3 ] && echo "  Got $(wc -c < /tmp/tts-test2.mp3) bytes" || echo "  Empty"

echo ""
echo "=== [3] daveai.tech /api/chat — POST ==="
curl -sk --max-time 10 \
  -X POST https://daveai.tech/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"hello"}' \
  -w "\nHTTP %{http_code}\n"

echo ""
echo "=== [4] daveai.tech /api/health — full response ==="
curl -sk --max-time 5 https://daveai.tech/api/health
echo ""

echo ""
echo "=== [5] game.daveai.tech — where does 302 go? ==="
curl -sk --max-time 5 -I https://game.daveai.tech/ 2>&1 | grep -iE "location:|HTTP/"

echo ""
echo "=== [6] apps.daveai.tech — where does 302 go? ==="
curl -sk --max-time 5 -I https://apps.daveai.tech/ 2>&1 | grep -iE "location:|HTTP/"

echo ""
echo "=== [7] Check daveai.tech Nginx config — what is port 9091? ==="
grep -n "9091\|proxy_pass\|location" /etc/nginx/sites-enabled/daveai.tech | head -30

echo ""
echo "=== [8] hermestv /api/tts/speak route ==="
curl -sk --max-time 5 \
  -X POST https://hermestv.daveai.tech/api/tts/speak \
  -H "Content-Type: application/json" \
  -d '{"text":"test"}' \
  -o /dev/null -w "HTTP %{http_code}\n"
