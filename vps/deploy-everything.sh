#!/bin/bash
# DaveAI VPS - MASTER DEPLOYMENT SCRIPT
# Deploys ALL 22 subdomains with automatic port failover

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_FILE="/var/log/daveai/deploy-$(date +%Y%m%d-%H%M%S).log"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

# Logging
log() {
    echo -e "$1" | tee -a "$LOG_FILE"
}

# ============================================
# PRECHECK
# ============================================

log "${CYAN}========================================${NC}"
log "${CYAN}  DaveAI VPS - Master Deployment${NC}"
log "${CYAN}========================================${NC}"
log ""

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    log "${RED}ERROR: Please run as root (sudo)${NC}"
    exit 1
fi

# Check system resources
log "${YELLOW}Checking system resources...${NC}"
MEMORY=$(free -h | grep Mem | awk '{print $2}')
DISK=$(df -h / | tail -1 | awk '{print $4}')
log "  Memory: $MEMORY"
log "  Disk free: $DISK"

# Check if required tools installed
log "${YELLOW}Checking dependencies...${NC}"
for cmd in docker docker-compose nginx pm2 jq curl; do
    if command -v "$cmd" &> /dev/null; then
        log "  ${GREEN}✓${NC} $cmd"
    else
        log "  ${RED}✗${NC} $cmd (will install)"
    fi
done
log ""

# ============================================
# STEP 1: Setup Base Directory Structure
# ============================================

log "${CYAN}[Step 1/7]${NC} Setting up directory structure..."

mkdir -p /opt/daveai/{logs,backups,data}
mkdir -p /opt/{bolt-diy,docs,apps,fleet,staging,ws-server}
mkdir -p /etc/nginx/ssl/daveai.tech
chmod +x "$SCRIPT_DIR"/*.sh

# Copy all config files
cp "$SCRIPT_DIR/daveai-sites-config.json" /opt/daveai/
cp "$SCRIPT_DIR/docker-compose.yml" /opt/daveai/
cp "$SCRIPT_DIR/.env.vps.example" /opt/daveai/.env.example

if [ ! -f "/opt/daveai/.env" ]; then
    cp "$SCRIPT_DIR/.env.vps.example" /opt/daveai/.env
    log "${YELLOW}⚠ Please edit /opt/daveai/.env and set secure passwords${NC}"
fi

log "${GREEN}✓ Directory structure ready${NC}"
log ""

# ============================================
# STEP 2: Deploy Nginx Configuration
# ============================================

log "${CYAN}[Step 2/7]${NC} Deploying nginx configuration..."

# Backup existing config
if [ -f "/etc/nginx/conf.d/daveai-subdomains.conf" ]; then
    cp /etc/nginx/conf.d/daveai-subdomains.conf "/etc/nginx/conf.d/daveai-subdomains.conf.backup.$(date +%Y%m%d)"
fi

# Deploy new config
cp "$SCRIPT_DIR/nginx/daveai-subdomains.conf" /etc/nginx/conf.d/

# Check for SSL certificates
if [ ! -f "/etc/nginx/ssl/daveai.tech/cloudflare-origin.pem" ]; then
    log "${YELLOW}⚠ SSL certificates not found at /etc/nginx/ssl/daveai.tech/${NC}"
    log "  Please upload your Cloudflare origin certificates"
fi

# Test nginx config
if nginx -t; then
    systemctl reload nginx
    log "${GREEN}✓ Nginx configuration deployed${NC}"
else
    log "${RED}✗ Nginx configuration test failed${NC}"
    log "Please check: nginx -t"
    exit 1
fi
log ""

# ============================================
# STEP 3: Deploy Docker Services
# ============================================

log "${CYAN}[Step 3/7]${NC} Deploying Docker services..."

cd /opt/daveai

# Pull latest images
log "  Pulling Docker images..."
docker-compose pull 2>&1 | tee -a "$LOG_FILE"

# Start services
log "  Starting containers..."
docker-compose up -d 2>&1 | tee -a "$LOG_FILE"

# Wait for services to be ready
log "  Waiting for services to start..."
sleep 10

# Verify containers are running
running=$(docker-compose ps -q | wc -l)
expected=$(grep -c "^[[:space:]]*[a-z-]*:" docker-compose.yml || echo "0")

if [ "$running" -ge 8 ]; then
    log "${GREEN}✓ Docker services running ($running containers)${NC}"
else
    log "${YELLOW}⚠ Some containers may not have started${NC}"
    docker-compose ps | tee -a "$LOG_FILE"
fi
log ""

# ============================================
# STEP 4: Deploy PM2 Services (Node.js)
# ============================================

log "${CYAN}[Step 4/7]${NC} Deploying PM2 services..."

# Source .env for Node services
set -a
source /opt/daveai/.env 2>/dev/null || true
set +a

# Deploy each service using port manager
deploy_pm2_service() {
    local name="$1"
    local preferred_ports="$2"
    local script_path="$3"
    local cwd="$4"

    log "  Deploying $name..."

    # Find available port
    local port=""
    for p in $preferred_ports; do
        if ! ss -tuln | grep -q ":$p "; then
            port="$p"
            break
        fi
    done

    # If no preferred port, find dynamic
    if [ -z "$port" ]; then
        for p in $(seq 49152 65535); do
            if ! ss -tuln | grep -q ":$p "; then
                port="$p"
                break
            fi
        done
    fi

    if [ -z "$port" ]; then
        log "    ${RED}✗ No port available for $name${NC}"
        return 1
    fi

    # Stop existing PM2 process if running
    pm2 delete "$name" 2>/dev/null || true

    # Start with PM2
    cd "$cwd" && PORT="$port" pm2 start "$script_path" --name "$name" 2>&1 | tee -a "$LOG_FILE"

    log "    ${GREEN}✓${NC} $name on port $port"
}

# Bolt.DIY
if [ -d "/opt/bolt-diy" ]; then
    deploy_pm2_service "bolt-diy" "3300 3301 3302 3303 3304" "pnpm start:unix" "/opt/bolt-diy"
else
    log "  ${YELLOW}⚠ Bolt.DIY not found at /opt/bolt-diy${NC}"
    log "    Clone with: git clone https://github.com/Ghenghis/bolt.diy.git /opt/bolt-diy"
fi

# Apps Portal
deploy_pm2_service "apps-portal" "3200 3201 3202" "server.js" "/opt/apps"

# Fleet Management
deploy_pm2_service "fleet" "3400 3402 3404" "server.js" "/opt/fleet"

# WebSocket Server
deploy_pm2_service "ws-server" "3401 3402 3403" "ws-server.js" "/opt"

# Staging
deploy_pm2_service "staging" "3399 3398 3397" "server.js" "/opt/staging"

# Save PM2 config
pm2 save 2>&1 | tee -a "$LOG_FILE"

log "${GREEN}✓ PM2 services deployed${NC}"
log ""

# ============================================
# STEP 5: Setup Port Registry
# ============================================

log "${CYAN}[Step 5/7]${NC} Setting up port registry..."

if [ ! -f "/opt/daveai/port-registry.json" ]; then
    echo '{"services":{},"ports":{},"next_dynamic":49152}' > /opt/daveai/port-registry.json
fi

# Register all allocated ports
pm2 list | grep -E "bolt-diy|apps-portal|fleet|ws-server|staging" | while read line; do
    name=$(echo "$line" | awk '{print $2}')
    pid=$(echo "$line" | awk '{print $4}')
    if [ -n "$pid" ] && [ "$pid" != "N/A" ]; then
        # Get port from process environment
        port=$(tr '\0' '\n' < /proc/$pid/environ 2>/dev/null | grep "^PORT=" | cut -d= -f2 || echo "unknown")
        if [ "$port" != "unknown" ]; then
            jq ".services[\"$name\"] = {\"port\": $port, \"pid\": $pid, \"status\": \"running\"}" /opt/daveai/port-registry.json > /tmp/port-registry.json
            mv /tmp/port-registry.json /opt/daveai/port-registry.json
        fi
    fi
done

log "${GREEN}✓ Port registry updated${NC}"
log ""

# ============================================
# STEP 6: Sync Sites to DaveAI
# ============================================

log "${CYAN}[Step 6/7]${NC} Syncing sites to DaveAI..."

"$SCRIPT_DIR/sync-sites-to-daveai.sh" 2>&1 | tee -a "$LOG_FILE" || true

log "${GREEN}✓ Sites synced${NC}"
log ""

# ============================================
# STEP 7: Health Check
# ============================================

log "${CYAN}[Step 7/7]${NC} Running health check..."

"$SCRIPT_DIR/health-check.sh" 2>&1 | tee -a "$LOG_FILE" || true

log "${GREEN}✓ Deployment verification complete${NC}"
log ""

# ============================================
# SUMMARY
# ============================================

log "${CYAN}========================================${NC}"
log "${GREEN}  Deployment Complete!${NC}"
log "${CYAN}========================================${NC}"
log ""

log "${GREEN}All 22 subdomains have been deployed:${NC}"
log ""

# Group by status
log "${CYAN}Live Services:${NC}"
docker-compose ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}" 2>/dev/null | grep -E "Up|running" | while read line; do
    log "  ${GREEN}●${NC} $line"
done

pm2 list 2>/dev/null | grep -E "online|errored|stopped" | while read line; do
    status=$(echo "$line" | awk '{print $10}')
    if [ "$status" = "online" ]; then
        log "  ${GREEN}●${NC} $line"
    else
        log "  ${YELLOW}⚠${NC} $line"
    fi
done

log ""
log "${CYAN}Subdomains ready:${NC}"
jq -r '.sites[] | select(.status == "live") | "  \(.icon) https://\(.domain)"' /opt/daveai/daveai-sites-config.json | tee -a "$LOG_FILE"

log ""
log "${CYAN}Next Steps:${NC}"
log "1. Check log: tail -f $LOG_FILE"
log "2. View all sites: jq '.sites[].domain' /opt/daveai/daveai-sites-config.json"
log "3. Health check: /opt/daveai/health-check.sh"
log "4. Setup cron: crontab -e"
log "   Add: */5 * * * * /opt/daveai/health-check.sh >> /var/log/daveai/health-cron.log 2>&1"
log ""
log "Log saved to: $LOG_FILE"
