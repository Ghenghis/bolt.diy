#!/usr/bin/env bash
set -Eeuo pipefail

service_dir="/opt/daveai/services/monitoring"
nginx_target="/etc/nginx/sites-enabled/monitor.daveai.tech"
backup_dir="/opt/daveai/backups/$(date -u +%Y%m%dT%H%M%SZ)-monitor-activation"

mkdir -p "$backup_dir" /opt/daveai/data/grafana /opt/daveai/data/prometheus
chown 472:472 /opt/daveai/data/grafana
chown 65534:65534 /opt/daveai/data/prometheus

if [[ -f "$nginx_target" ]]; then
  cp -a "$nginx_target" "${backup_dir}/nginx.conf.before"
fi
for container in daveai-grafana daveai-prometheus daveai-node-exporter; do
  docker inspect "$container" > "${backup_dir}/${container}.before.json" 2>/dev/null || true
done

install -o root -g root -m 0644 "${service_dir}/nginx.conf" "$nginx_target"
cd "$service_dir"
docker compose pull
docker compose up -d

for attempt in $(seq 1 120); do
  grafana_ok=0
  prometheus_ok=0
  node_ok=0
  curl -fsS http://127.0.0.1:3030/api/health > "${backup_dir}/grafana-health.json" && grafana_ok=1 || true
  curl -fsS http://127.0.0.1:9090/-/ready > "${backup_dir}/prometheus-ready.txt" && prometheus_ok=1 || true
  curl -fsS http://127.0.0.1:9100/metrics > "${backup_dir}/node-metrics.txt" && node_ok=1 || true
  if [[ "$grafana_ok" -eq 1 && "$prometheus_ok" -eq 1 && "$node_ok" -eq 1 ]]; then
    break
  fi
  if [[ "$attempt" -eq 120 ]]; then
    echo "Monitoring services did not become reachable; restoring Nginx configuration." >&2
    if [[ -f "${backup_dir}/nginx.conf.before" ]]; then
      cp -a "${backup_dir}/nginx.conf.before" "$nginx_target"
    else
      rm -f "$nginx_target"
    fi
    nginx -t
    systemctl reload nginx
    exit 1
  fi
  sleep 1
done

for attempt in $(seq 1 45); do
  query="$(curl -fsSG http://127.0.0.1:9090/api/v1/query --data-urlencode 'query=up{job="node"}')"
  if jq -e '.status == "success" and .data.result[0].value[1] == "1"' <<< "$query" >/dev/null; then
    printf '%s\n' "$query" > "${backup_dir}/prometheus-node-up.json"
    break
  fi
  if [[ "$attempt" -eq 45 ]]; then
    echo "Prometheus did not report node exporter as up." >&2
    exit 1
  fi
  sleep 1
done

curl -fsS 'http://127.0.0.1:3030/api/search?query=DaveAI%20VPS%20Overview' \
  > "${backup_dir}/grafana-dashboard-search.json"
jq -e 'map(select(.uid == "daveai-node-overview")) | length == 1' \
  "${backup_dir}/grafana-dashboard-search.json" >/dev/null

if ! nginx -t; then
  echo "Nginx validation failed; restoring previous configuration." >&2
  if [[ -f "${backup_dir}/nginx.conf.before" ]]; then
    cp -a "${backup_dir}/nginx.conf.before" "$nginx_target"
  else
    rm -f "$nginx_target"
  fi
  nginx -t
  exit 1
fi

systemctl reload nginx
printf 'activated=monitor host=monitor.daveai.tech grafana=3030 prometheus=9090 node_exporter=9100 visibility=protected backup=%s\n' "$backup_dir"
