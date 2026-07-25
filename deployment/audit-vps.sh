#!/usr/bin/env bash
# VPS live audit: containers, ports, nginx, HTTP codes for all subdomains.
# Run ON the VPS: bash /opt/authelia/audit-vps.sh
# Or from workstation: ssh root@187.77.30.206 'bash -s' < deployment/audit-vps.sh
set -euo pipefail

echo "================================================================"
echo " DaveAI.tech VPS Audit — $(date)"
echo "================================================================"

echo ""
echo "─── Docker containers ───────────────────────────────────────────"
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' 2>/dev/null || echo "  (docker not available)"

echo ""
echo "─── PM2 processes ───────────────────────────────────────────────"
pm2 list 2>/dev/null || echo "  (pm2 not available)"

echo ""
echo "─── Listening ports (127.0.0.1 + 0.0.0.0) ─────────────────────"
ss -tlnp 2>/dev/null | grep -E ':(3001|3011|3080|3103|3333|5050|5173|7700|8083|8787|8888|9091)' || \
  netstat -tlnp 2>/dev/null | grep -E ':(3001|3011|3080|3103|3333|5050|5173|7700|8083|8787|8888|9091)' || \
  echo "  (ss/netstat not available)"

echo ""
echo "─── Authelia health ─────────────────────────────────────────────"
curl -s -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1:9091/api/health 2>/dev/null || echo "  (unreachable)"

echo ""
echo "─── nginx syntax ────────────────────────────────────────────────"
nginx -t 2>&1 || true

echo ""
echo "─── nginx sites enabled ─────────────────────────────────────────"
ls -1 /etc/nginx/sites-enabled/ 2>/dev/null || echo "  (not found)"

echo ""
echo "─── HTTP status for all subdomains ──────────────────────────────"
for host in \
  daveai.tech \
  auth.daveai.tech \
  bolt.daveai.tech \
  webui.daveai.tech \
  hermes.daveai.tech \
  hermes-webui.daveai.tech \
  voice.daveai.tech \
  openhands.daveai.tech \
  hermestv.daveai.tech \
  iptv.daveai.tech \
  iptv-restream.daveai.tech \
  hermes3d.daveai.tech \
  dev.daveai.tech \
  diy.daveai.tech \
  fleet.daveai.tech \
  staging.daveai.tech; do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "https://$host/" 2>/dev/null || echo "ERR")
  printf "  %-40s %s\n" "$host" "$code"
done

echo ""
echo "─── voice /voices endpoint ──────────────────────────────────────"
curl -s --max-time 5 "https://voice.daveai.tech/voices" | head -c 300 2>/dev/null || echo "  (unreachable)"

echo ""
echo "─── iptv /playlist endpoint ─────────────────────────────────────"
curl -s -o /dev/null -w 'HTTP %{http_code}\n' --max-time 5 "https://iptv.daveai.tech/playlist" 2>/dev/null || echo "  (unreachable)"

echo ""
echo "================================================================"
echo " Audit complete"
echo "================================================================"
