#!/usr/bin/env bash
set -euo pipefail

CONF="/etc/nginx/sites-available/openhands.daveai.tech"

cat > "$CONF" <<'ENDOFNGINX'
server {
    listen 80;
    server_name openhands.daveai.tech;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name openhands.daveai.tech;

    ssl_certificate     /etc/nginx/ssl/daveai.tech/cloudflare-origin.pem;
    ssl_certificate_key /etc/nginx/ssl/daveai.tech/cloudflare-origin.key;

    location / {
        proxy_pass         http://127.0.0.1:3333;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade $http_upgrade;
        proxy_set_header   Connection "upgrade";
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
ENDOFNGINX

echo "Config written. Testing..."
nginx -t && nginx -s reload && echo "NGINX_OK"
