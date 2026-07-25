#!/usr/bin/env bash
set -Eeuo pipefail

service_id="${1:-}"
case "$service_id" in
  diy)       host="diy.daveai.tech";       port="3300"; visibility="protected" ;;
  dev)       host="dev.daveai.tech";       port="3398"; visibility="protected" ;;
  staging)   host="staging.daveai.tech";   port="3399"; visibility="protected" ;;
  fleet)     host="fleet.daveai.tech";     port="3400"; visibility="protected" ;;
  ws)        host="ws.daveai.tech";        port="3401"; visibility="public" ;;
  hermes3d)  host="hermes3d.daveai.tech";  port="3600"; visibility="public" ;;
  *)
    echo "Usage: $0 {diy|dev|staging|fleet|ws|hermes3d}" >&2
    exit 64
    ;;
esac

suite_dir="/opt/daveai-subdomain-suite"
nginx_target="/etc/nginx/sites-enabled/${host}"
backup_dir="/opt/daveai/backups/$(date -u +%Y%m%dT%H%M%SZ)-${service_id}-activation"
template="${suite_dir}/nginx/${visibility}-node-service.conf"
candidate="$(mktemp)"
app_name="daveai-${service_id}"

cleanup() {
  rm -f "$candidate"
}
trap cleanup EXIT

mkdir -p "$backup_dir"
if [[ -f "$nginx_target" ]]; then
  cp -a "$nginx_target" "${backup_dir}/nginx.conf.before"
fi
pm2 jlist > "${backup_dir}/pm2.before.json"

sed -e "s/__HOST__/${host}/g" -e "s/__PORT__/${port}/g" "$template" > "$candidate"
install -o root -g root -m 0644 "$candidate" "$nginx_target"

if pm2 describe "$app_name" >/dev/null 2>&1; then
  pm2 restart "$app_name" --update-env
else
  pm2 start "${suite_dir}/ecosystem.config.cjs" --only "$app_name"
fi

for attempt in $(seq 1 25); do
  if curl -fsS "http://127.0.0.1:${port}/health" > "${backup_dir}/health.json"; then
    break
  fi
  if [[ "$attempt" -eq 25 ]]; then
    echo "${app_name} failed its local health check; restoring Nginx configuration." >&2
    if [[ -f "${backup_dir}/nginx.conf.before" ]]; then
      cp -a "${backup_dir}/nginx.conf.before" "$nginx_target"
    else
      rm -f "$nginx_target"
    fi
    nginx -t
    systemctl reload nginx
    exit 1
  fi
  sleep 0.4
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
pm2 save
printf 'activated=%s host=%s port=%s visibility=%s backup=%s\n' \
  "$service_id" "$host" "$port" "$visibility" "$backup_dir"
