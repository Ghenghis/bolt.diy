#!/usr/bin/env bash
set -Eeuo pipefail

service_dir="/opt/daveai/services/gitea"
data_dir="/opt/daveai/data/gitea"
nginx_target="/etc/nginx/sites-enabled/git.daveai.tech"
backup_dir="/opt/daveai/backups/$(date -u +%Y%m%dT%H%M%SZ)-git-activation"

mkdir -p "$backup_dir" "$data_dir"
if [[ -f "$nginx_target" ]]; then
  cp -a "$nginx_target" "${backup_dir}/nginx.conf.before"
fi
docker inspect daveai-gitea > "${backup_dir}/container.before.json" 2>/dev/null || true

install -o root -g root -m 0644 "${service_dir}/nginx.conf" "$nginx_target"
cd "$service_dir"
docker compose pull
docker compose up -d

for attempt in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:3301/api/healthz > "${backup_dir}/health.json"; then
    break
  fi
  if [[ "$attempt" -eq 90 ]]; then
    echo "Gitea did not become healthy; restoring Nginx configuration." >&2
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
printf 'activated=git host=git.daveai.tech port=3301 visibility=protected backup=%s\n' "$backup_dir"
