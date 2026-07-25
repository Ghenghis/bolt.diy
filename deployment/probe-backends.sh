#!/usr/bin/env bash
# Probe real backend endpoints so nginx routes match reality.
set +e

probe() {
  local base="$1"; shift
  echo "=========== $base ==========="
  for path in "$@"; do
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$base$path" 2>/dev/null)
    printf '  %-28s %s\n' "$path" "$code"
  done
}

echo "##### VOICE (edge-tts :5050) #####"
probe "http://127.0.0.1:5050" "/" "/voices" "/api/voices" "/v1/voices" "/v1/models" \
  "/api/tts" "/tts" "/v1/audio/speech" "/openai/v1/audio/speech" "/health" "/docs"

echo ""
echo "##### IPTV (:3103) #####"
probe "http://127.0.0.1:3103" "/" "/playlist" "/playlist.m3u" "/playlist.m3u8" \
  "/api/playlist" "/channels" "/api/channels" "/epg" "/epg.xml" "/health" "/api"

echo ""
echo "##### OPENHANDS (:3333) #####"
probe "http://127.0.0.1:3333" "/" "/api" "/health"
echo "  --- anything listening on 3333? ---"
ss -tlnp 2>/dev/null | grep ':3333' || echo "  NOTHING on 3333"
echo "  --- pm2 openhands? ---"
pm2 list 2>/dev/null | grep -i openhand || echo "  no pm2 openhands process"
echo "  --- docker openhands? ---"
docker ps -a --format '{{.Names}} {{.Status}}' 2>/dev/null | grep -i openhand || echo "  no openhands container"

echo ""
echo "##### deployed openhands nginx config (error handling) #####"
grep -nE 'proxy_pass|intercept|error_page|return|location|@' /etc/nginx/sites-enabled/openhands.daveai.tech 2>/dev/null | head -40

echo ""
echo "##### deployed voice nginx config (locations) #####"
grep -nE 'proxy_pass|location|return' /etc/nginx/sites-enabled/voice.daveai.tech 2>/dev/null | head -30

echo ""
echo "##### deployed iptv nginx config (locations) #####"
grep -nE 'proxy_pass|location|return' /etc/nginx/sites-enabled/iptv.daveai.tech 2>/dev/null | head -30
