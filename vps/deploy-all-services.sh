#!/bin/bash
# DaveAI VPS - Complete Service Deployment with Port Failover
# This script deploys all missing services with automatic port fallback

set -e

# Configuration
REGISTRY_FILE="/opt/daveai/port-registry.json"
NGINX_CONF="/etc/nginx/conf.d/daveai-subdomains.conf"
PM2_CONFIG="/opt/daveai/ecosystem.config.js"
DOCKER_COMPOSE="/opt/daveai/docker-compose.yml"
LOG_DIR="/var/log/daveai"

# Color output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Initialize registry
init_registry() {
    if [ ! -f "$REGISTRY_FILE" ]; then
        mkdir -p "$(dirname $REGISTRY_FILE)"
        echo '{"services":{},"ports":{},"next_dynamic":49152}' > "$REGISTRY_FILE"
    fi
    mkdir -p "$LOG_DIR"
}

# Find available port with fallback
find_port() {
    local preferred_ports="$1"
    local service="$2"

    # Try preferred ports first
    for port in $preferred_ports; do
        if ! ss -tuln | grep -q ":$port "; then
            echo "$port"
            return 0
        fi
    done

    # Fall back to dynamic range
    local next_port=$(jq -r '.next_dynamic' "$REGISTRY_FILE")
    for port in $(seq $next_port 65535); do
        if ! ss -tuln | grep -q ":$port "; then
            # Update registry
            jq ".next_dynamic = $((port + 1))" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
            mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"
            echo "$port"
            return 0
        fi
    done

    echo "ERROR: No available ports" >&2
    return 1
}

# Allocate and register port
allocate_port() {
    local service="$1"
    local preferred="$2"

    local port=$(find_port "$preferred" "$service")
    if [ $? -ne 0 ]; then
        return 1
    fi

    # Register in port registry
    jq ".services[\"$service\"] = {\"port\": $port, \"allocated\": \"$(date -Iseconds)\", \"status\": \"allocated\"}" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
    mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"

    echo "$port"
}

# Deploy service
deploy_service() {
    local name="$1"
    local type="$2"  # pm2, docker, systemd
    local port="$3"
    local cmd="$4"

    echo -e "${CYAN}Deploying $name on port $port...${NC}"

    case "$type" in
        pm2)
            # Check if already running
            if pm2 describe "$name" > /dev/null 2>&1; then
                echo -e "${YELLOW}$name already running, restarting...${NC}"
                pm2 restart "$name"
            else
                # Start with PM2
                PORT=$port eval "$cmd"
                pm2 start --name "$name" -f -- "$cmd"
            fi
            ;;
        docker)
            # Docker deployment
            PORT=$port eval "$cmd"
            ;;
        systemd)
            # Create systemd service
            cat > "/etc/systemd/system/$name.service" << EOF
[Unit]
Description=$name
After=network.target

[Service]
Type=simple
Environment=PORT=$port
ExecStart=$cmd
Restart=always
RestartSec=10
User=root

[Install]
WantedBy=multi-user.target
EOF
            systemctl daemon-reload
            systemctl enable "$name"
            systemctl restart "$name"
            ;;
    esac

    # Update registry
    jq ".services[\"$name\"].status = \"running\"" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
    mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"

    echo -e "${GREEN}✓ $name deployed on port $port${NC}"
}

# ============================================
# DEPLOY ALL SERVICES
# ============================================

main() {
    echo -e "${CYAN}========================================${NC}"
    echo -e "${CYAN}  DaveAI VPS - Complete Deployment${NC}"
    echo -e "${CYAN}========================================${NC}"
    echo ""

    init_registry

    # 1. BOLT.DIY (diy.daveai.tech)
    echo -e "${YELLOW}[1/10] Bolt.DIY...${NC}"
    BOLT_PORT=$(allocate_port "bolt-diy" "3300 3301 3302 3303 3304")
    # Clone and setup if not exists
    if [ ! -d "/opt/bolt-diy" ]; then
        git clone https://github.com/Ghenghis/bolt.diy.git /opt/bolt-diy
        cd /opt/bolt-diy
        pnpm install
        pnpm run build
    fi
    cd /opt/bolt-diy
    deploy_service "bolt-diy" "pm2" "$BOLT_PORT" "pnpm start:unix"

    # 2. DOCS (docs.daveai.tech)
    echo -e "${YELLOW}[2/10] Documentation...${NC}"
    DOCS_PORT=$(allocate_port "docs" "3100 3101 3102")
    # Use a simple docs server or MkDocs
    if [ ! -d "/opt/docs" ]; then
        mkdir -p /opt/docs
        # Create simple doc server
        cat > /opt/docs/server.js << 'EOF'
const http = require('http');
const fs = require('fs');
const path = require('path');
const PORT = process.env.PORT || 3100;
const server = http.createServer((req, res) => {
    res.writeHead(200, {'Content-Type': 'text/html'});
    res.end('<h1>DaveAI Documentation</h1><p>Coming soon...</p>');
});
server.listen(PORT, () => console.log(`Docs server on port ${PORT}`));
EOF
    fi
    cd /opt/docs
    deploy_service "docs" "pm2" "$DOCS_PORT" "node server.js"

    # 3. DATABASE ADMIN (db.daveai.tech)
    echo -e "${YELLOW}[3/10] Database Admin...${NC}"
    DB_PORT=$(allocate_port "db-admin" "8080 8081 8082")
    # Use Adminer or phpMyAdmin in Docker
    docker run -d --name db-admin \
        -p $DB_PORT:8080 \
        --restart unless-stopped \
        adminer:latest 2>/dev/null || docker start db-admin 2>/dev/null || true

    # 4. MONITORING (monitor.daveai.tech)
    echo -e "${YELLOW}[4/10] Monitoring...${NC}"
    MONITOR_PORT=$(allocate_port "monitoring" "3000")
    # Grafana in Docker
    if ! docker ps | grep -q grafana; then
        docker run -d --name grafana \
            -p $MONITOR_PORT:3000 \
            -v grafana-storage:/var/lib/grafana \
            --restart unless-stopped \
            grafana/grafana:latest 2>/dev/null || true
    fi

    # 5. GIT SERVER (git.daveai.tech)
    echo -e "${YELLOW}[5/10] Git Server...${NC}"
    GIT_PORT=$(allocate_port "git-server" "3301 3302 3303")
    # Gitea in Docker
    if ! docker ps | grep -q gitea; then
        docker run -d --name gitea \
            -p $GIT_PORT:3000 \
            -p 222:22 \
            -v gitea-data:/data \
            --restart unless-stopped \
            gitea/gitea:latest 2>/dev/null || true
    fi

    # 6. WEBSOCKET SERVER (ws.daveai.tech)
    echo -e "${YELLOW}[6/10] WebSocket Server...${NC}"
    WS_PORT=$(allocate_port "websocket" "3401 3402 3403")
    cat > /opt/ws-server.js << 'EOF'
const WebSocket = require('ws');
const PORT = process.env.PORT || 3401;
const wss = new WebSocket.Server({ port: PORT });
console.log(`WebSocket server on port ${PORT}`);
wss.on('connection', (ws) => {
    ws.on('message', (message) => {
        wss.clients.forEach(client => {
            if (client.readyState === WebSocket.OPEN) {
                client.send(message);
            }
        });
    });
});
EOF
    cd /opt && npm install ws 2>/dev/null || true
    deploy_service "ws-server" "pm2" "$WS_PORT" "node /opt/ws-server.js"

    # 7. APPS PORTAL (apps.daveai.tech)
    echo -e "${YELLOW}[7/10] Apps Portal...${NC}"
    APPS_PORT=$(allocate_port "apps" "3200 3201 3202")
    # Simple apps dashboard
    cat > /opt/apps/server.js << 'EOF'
const express = require('express');
const app = express();
const PORT = process.env.PORT || 3200;
app.get('/', (req, res) => {
    res.send(`
        <h1>DaveAI Apps Portal</h1>
        <ul>
            <li><a href="https://daveai.tech">DaveAI Main</a></li>
            <li><a href="https://diy.daveai.tech">Bolt.DIY</a></li>
            <li><a href="https://openhands.daveai.tech">OpenHands</a></li>
            <li><a href="https://hermestv.daveai.tech">HermesTV</a></li>
            <li><a href="https://iptv.daveai.tech">IPTV</a></li>
        </ul>
    `);
});
app.listen(PORT, () => console.log(`Apps portal on port ${PORT}`));
EOF
    cd /opt/apps && npm install express 2>/dev/null || true
    deploy_service "apps-portal" "pm2" "$APPS_PORT" "node /opt/apps/server.js"

    # 8. FLEET MANAGEMENT (fleet.daveai.tech)
    echo -e "${YELLOW}[8/10] Fleet Management...${NC}"
    FLEET_PORT=$(allocate_port "fleet" "3400 3402 3404")
    cat > /opt/fleet/server.js << 'EOF'
const express = require('express');
const app = express();
const PORT = process.env.PORT || 3400;
app.get('/', (req, res) => res.send('<h1>Fleet Management</h1><p>Coming soon...</p>'));
app.listen(PORT, () => console.log(`Fleet on port ${PORT}`));
EOF
    cd /opt/fleet && npm install express 2>/dev/null || true
    deploy_service "fleet" "pm2" "$FLEET_PORT" "node /opt/fleet/server.js"

    # 9. STAGING (staging.daveai.tech)
    echo -e "${YELLOW}[9/10] Staging Environment...${NC}"
    STAGING_PORT=$(allocate_port "staging" "3399 3398 3397")
    cat > /opt/staging/server.js << 'EOF'
const express = require('express');
const app = express();
const PORT = process.env.PORT || 3399;
app.get('/', (req, res) => res.send('<h1>Staging Environment</h1><p>Development builds...</p>'));
app.listen(PORT, () => console.log(`Staging on port ${PORT}`));
EOF
    cd /opt/staging && npm install express 2>/dev/null || true
    deploy_service "staging" "pm2" "$STAGING_PORT" "node /opt/staging/server.js"

    # 10. GAME SERVER (game.daveai.tech) - Placeholder
    echo -e "${YELLOW}[10/10] Game Server (placeholder)...${NC}"
    GAME_PORT=$(allocate_port "game" "3500 3501 3502")
    echo -e "${YELLOW}Note: Game server backend not yet built${NC}"
    echo -e "${YELLOW}Port $GAME_PORT reserved for future use${NC}"
    jq ".services[\"game-server\"] = {\"port\": $GAME_PORT, \"status\": \"reserved\"}" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
    mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"

    # Reload nginx
    echo -e "${CYAN}Reloading nginx...${NC}"
    nginx -t && systemctl reload nginx

    # Summary
    echo ""
    echo -e "${GREEN}========================================${NC}"
    echo -e "${GREEN}  Deployment Complete!${NC}"
    echo -e "${GREEN}========================================${NC}"
    echo ""
    echo "Port Registry:"
    jq -r '.services | to_entries[] | "  \(.key): port \(.value.port) (\(.value.status))"' "$REGISTRY_FILE"
    echo ""
    echo "Subdomains:"
    echo "  diy.daveai.tech     → Port $BOLT_PORT"
    echo "  docs.daveai.tech    → Port $DOCS_PORT"
    echo "  db.daveai.tech      → Port $DB_PORT"
    echo "  monitor.daveai.tech → Port $MONITOR_PORT"
    echo "  git.daveai.tech     → Port $GIT_PORT"
    echo "  ws.daveai.tech      → Port $WS_PORT"
    echo "  apps.daveai.tech    → Port $APPS_PORT"
    echo "  fleet.daveai.tech   → Port $FLEET_PORT"
    echo "  staging.daveai.tech → Port $STAGING_PORT"
    echo "  game.daveai.tech    → Port $GAME_PORT (reserved)"
}

# Run main
main "$@"
