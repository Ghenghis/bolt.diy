#!/usr/bin/env bash
# full-audit.sh — Real live audit of all DaveAI.tech systems. No mocks.
set -euo pipefail

SUBDOMAINS=(
  "daveai.tech"
  "apps.daveai.tech"
  "auth.daveai.tech"
  "bolt.daveai.tech"
  "webui.daveai.tech"
  "hermes.daveai.tech"
  "hermes-webui.daveai.tech"
  "voice.daveai.tech"
  "openhands.daveai.tech"
  "hermestv.daveai.tech"
  "iptv.daveai.tech"
  "iptv-restream.daveai.tech"
  "hermes3d.daveai.tech"
  "dev.daveai.tech"
  "diy.daveai.tech"
  "fleet.daveai.tech"
  "staging.daveai.tech"
  "game.daveai.tech"
)

echo "============================================================"
echo " DAVEAI.TECH LIVE AUDIT — $(date -u)"
echo "============================================================"

echo ""
echo "--- NGINX ---"
nginx -t 2>&1
echo ""

echo "--- DOCKER CONTAINERS ---"
docker ps --format "{{.Names}}\t{{.Status}}\t{{.Ports}}" | sort
echo ""

echo "--- PM2 PROCESSES ---"
pm2 list --no-color 2>/dev/null | grep -E 'online|stopped|errored' | awk '{print $4, $10, $18}' || pm2 list 2>/dev/null | tail -20
echo ""

echo "--- LISTENING PORTS (local) ---"
ss -tlnp | grep LISTEN | awk '{print $4, $6}' | sort
echo ""

echo "--- HTTP STATUS CHECKS ---"
printf "%-40s %s\n" "SUBDOMAIN" "STATUS"
printf "%-40s %s\n" "--------" "------"
for s in "${SUBDOMAINS[@]}"; do
  code=$(curl -sk --max-time 8 -o /dev/null -w "%{http_code}" "https://${s}/" 2>/dev/null || echo "ERR")
  printf "%-40s %s\n" "$s" "$code"
done

echo ""
echo "--- SPECIFIC ENDPOINT CHECKS ---"
# voice
voice_voices=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" "https://voice.daveai.tech/voices" 2>/dev/null || echo "ERR")
voice_tts=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" -X POST "https://voice.daveai.tech/tts" -H "Content-Type: application/json" -d '{"text":"test"}' 2>/dev/null || echo "ERR")
echo "voice /voices:          $voice_voices"
echo "voice /tts (POST):      $voice_tts"

# iptv
iptv_playlist=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" "https://iptv.daveai.tech/playlist" 2>/dev/null || echo "ERR")
iptv_channels=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" "https://iptv.daveai.tech/channels" 2>/dev/null || echo "ERR")
echo "iptv /playlist:         $iptv_playlist"
echo "iptv /channels:         $iptv_channels"

# hermestv api
htv_health=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" "https://hermestv.daveai.tech/api/health" 2>/dev/null || echo "ERR")
echo "hermestv /api/health:   $htv_health"

# openhands
oh_root=$(curl -sk --max-time 8 -o /dev/null -w "%{http_code}" "https://openhands.daveai.tech/" 2>/dev/null || echo "ERR")
echo "openhands /:            $oh_root"

# daveai apex APIs
apex_api=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" "https://daveai.tech/api/health" 2>/dev/null || echo "ERR")
apex_chat=$(curl -sk --max-time 5 -o /dev/null -w "%{http_code}" "https://daveai.tech/api/chat" 2>/dev/null || echo "ERR")
echo "daveai.tech /api/health: $apex_api"
echo "daveai.tech /api/chat:   $apex_chat"

echo ""
echo "--- NGINX CONFIGS IN SITES-ENABLED ---"
ls -la /etc/nginx/sites-enabled/

echo ""
echo "--- NGINX BACKEND PORTS (what each config proxies to) ---"
grep -h "proxy_pass" /etc/nginx/sites-enabled/* 2>/dev/null | sort -u

echo ""
echo "--- EDGE-TTS SERVICE ---"
pm2 describe edge-tts 2>/dev/null | grep -E 'status|pid|path|script' || echo "not in PM2"
# check actual process
pgrep -a python3 2>/dev/null | grep -i edge || pgrep -a node 2>/dev/null | grep -i tts || echo "no tts process found"
# check port 5050
ss -tlnp | grep 5050 || echo "port 5050 not listening"

echo ""
echo "--- VOICE.DAVEAI.TECH NGINX CONFIG ---"
cat /etc/nginx/sites-enabled/voice.daveai.tech 2>/dev/null || echo "no voice config"

echo ""
echo "--- IPTV NGINX CONFIG ---"
cat /etc/nginx/sites-enabled/iptv.daveai.tech 2>/dev/null || echo "no iptv config"

echo ""
echo "--- DAVEAI.TECH APEX — PORT 3001 ---"
ss -tlnp | grep 3001 || echo "port 3001 not listening"
curl -sk --max-time 5 http://127.0.0.1:3001/ -o /dev/null -w "local 3001: HTTP %{http_code}\n" || echo "local 3001: unreachable"

echo ""
echo "--- HERMESTV PORT 3011 + 3080 ---"
curl -sk --max-time 5 http://127.0.0.1:3011/api/health -o /dev/null -w "local 3011/api/health: HTTP %{http_code}\n" || echo "3011: unreachable"
curl -sk --max-time 5 http://127.0.0.1:3080/ -o /dev/null -w "local 3080: HTTP %{http_code}\n" || echo "3080: unreachable"

echo ""
echo "============================================================"
echo " AUDIT COMPLETE"
echo "============================================================"
