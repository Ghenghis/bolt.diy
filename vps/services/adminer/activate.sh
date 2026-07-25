#!/usr/bin/env bash
set -Eeuo pipefail

service_dir="/opt/daveai/services/adminer"
nginx_target="/etc/nginx/sites-enabled/db.daveai.tech"
backup_dir="/opt/daveai/backups/$(date -u +%Y%m%dT%H%M%SZ)-db-activation"

mkdir -p "$backup_dir"
if [[ -f "$nginx_target" ]]; then
  cp -a "$nginx_target" "${backup_dir}/nginx.conf.before"
fi
docker inspect daveai-adminer > "${backup_dir}/container.before.json" 2>/dev/null || true

docker network inspect boltdiy_bolt-diy-network > "${backup_dir}/database-network.json"
install -o root -g root -m 0644 "${service_dir}/nginx.conf" "$nginx_target"

cd "$service_dir"
docker compose pull
docker compose up -d

for attempt in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8080/ > "${backup_dir}/adminer-login.html"; then
    break
  fi
  if [[ "$attempt" -eq 60 ]]; then
    echo "Adminer did not become reachable; restoring Nginx configuration." >&2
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

docker exec daveai-adminer php -r \
  '$s=@fsockopen("bolt-diy-postgres",5432,$e,$m,3); if(!$s){fwrite(STDERR,"database socket failed\n");exit(1);} fclose($s); echo "database socket ok\n";' \
  > "${backup_dir}/database-connectivity.txt"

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
printf 'activated=db host=db.daveai.tech port=8080 visibility=protected backup=%s\n' "$backup_dir"
