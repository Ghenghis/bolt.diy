#!/bin/bash
# DaveAI VPS - Health Checker with Auto-Recovery
# Checks all subdomains and services, restarts failed ones

# Configuration
HEALTH_LOG="/var/log/daveai/health-check.log"
REGISTRY="/opt/daveai/port-registry.json"
DISCORD_WEBHOOK="${DISCORD_WEBHOOK_URL:-}"
ALERT_THRESHOLD=3  # Consecutive failures before alerting

# Service definitions (subdomain:port:path)
SERVICES=(
    "daveai.tech:3001:/"
    "api.daveai.tech:8888:/api/health"
    "auth.daveai.tech:8888:/"
    "voice.daveai.tech:5050:/api/voices"
    "openhands.daveai.tech:3333:/"
    "hermestv.daveai.tech:3080:/"
    "iptv.daveai.tech:3103:/api/channels"
    "hermes-webui.daveai.tech:8787:/"
    "ai.daveai.tech:4000:/models"
    "diy.daveai.tech:3300:/"
    "docs.daveai.tech:3100:/"
    "db.daveai.tech:8080:/"
    "monitor.daveai.tech:3000:/"
    "git.daveai.tech:3301:/"
    "apps.daveai.tech:3200:/"
    "fleet.daveai.tech:3400:/"
    "ws.daveai.tech:3401:/"
)

# Initialize
mkdir -p "$(dirname $HEALTH_LOG)"
touch "$HEALTH_LOG"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$HEALTH_LOG"
}

# Check service health
check_service() {
    local subdomain="$1"
    local port="$2"
    local path="${3:-/}"
    local max_retries=3
    local retry_delay=2

    for ((i=1; i<=max_retries; i++)); do
        # Try localhost first (bypass nginx for internal check)
        response=$(curl -s -o /dev/null -w "%{http_code}" \
            --max-time 5 \
            "http://127.0.0.1:${port}${path}" 2>/dev/null)

        if [[ "$response" == "200" ]] || [[ "$response" == "302" ]]; then
            return 0
        fi

        # Try public URL as fallback
        response=$(curl -s -o /dev/null -w "%{http_code}" \
            --max-time 10 \
            "https://${subdomain}${path}" 2>/dev/null)

        if [[ "$response" == "200" ]] || [[ "$response" == "302" ]]; then
            return 0
        fi

        if [[ $i -lt $max_retries ]]; then
            sleep $retry_delay
        fi
    done

    return 1
}

# Get service manager type
get_service_manager() {
    local port="$1"

    # Check if it's a Docker container
    if docker ps --format "{{.Ports}}" | grep -q ":${port}->"; then
        echo "docker"
        return
    fi

    # Check if it's a PM2 process
    if pm2 list | grep -q "${port}"; then
        echo "pm2"
        return
    fi

    # Check systemd
    local service=$(systemctl list-units --type=service --state=running | grep ":${port}" | head -1 | awk '{print $1}')
    if [[ -n "$service" ]]; then
        echo "systemd:$service"
        return
    fi

    echo "unknown"
}

# Restart service
restart_service() {
    local subdomain="$1"
    local port="$2"
    local manager="$3"

    log "Attempting to restart $subdomain (port $port, manager: $manager)..."

    case "$manager" in
        docker)
            # Find container by port
            container=$(docker ps -a --format "{{.Names}}" --filter "publish=${port}")
            if [[ -n "$container" ]]; then
                docker restart "$container"
                log "Restarted Docker container: $container"
            fi
            ;;
        pm2)
            # Find PM2 process by port
            pm2 restart all --filter "${port}" 2>/dev/null || pm2 restart all
            log "Restarted PM2 processes"
            ;;
        systemd:*)
            service="${manager#systemd:}"
            systemctl restart "$service"
            log "Restarted systemd service: $service"
            ;;
        *)
            log "Unknown service manager for $subdomain, cannot restart"
            ;;
    esac

    # Wait for restart
    sleep 5

    # Verify restart
    if check_service "$subdomain" "$port"; then
        log "✓ $subdomain successfully restarted"
        return 0
    else
        log "✗ $subdomain failed to restart"
        return 1
    fi
}

# Send Discord alert
send_alert() {
    local message="$1"

    if [[ -n "$DISCORD_WEBHOOK" ]]; then
        curl -s -H "Content-Type: application/json" \
            -d "{\"content\":\"🚨 DaveAI Alert: $message\"}" \
            "$DISCORD_WEBHOOK" > /dev/null
    fi
}

# Check port availability and reassign if needed
check_port_conflict() {
    local port="$1"
    local expected_service="$2"

    # Check what's actually using the port
    port_info=$(ss -tuln | grep ":${port} ")
    if [[ -z "$port_info" ]]; then
        return 0  # Port is free
    fi

    # Check if it's the expected service
    pid=$(ss -tulnp | grep ":${port} " | awk '{print $7}' | cut -d',' -f2 | cut -d'=' -f2 | head -1)
    if [[ -n "$pid" ]]; then
        process=$(ps -p "$pid" -o comm= 2>/dev/null)
        log "Port $port is used by $process (PID: $pid)"
    fi

    return 0
}

# Main health check
main() {
    log "========================================"
    log "Starting Health Check"
    log "========================================"

    local failed_count=0
    local failed_services=""

    for service in "${SERVICES[@]}"; do
        IFS=':' read -r subdomain port path <<< "$service"

        log "Checking $subdomain (port $port)..."

        if check_service "$subdomain" "$port" "$path"; then
            log "✓ $subdomain is healthy"
        else
            log "✗ $subdomain is DOWN (port $port)"
            failed_count=$((failed_count + 1))
            failed_services="$failed_services $subdomain"

            # Get service manager and attempt restart
            manager=$(get_service_manager "$port")
            restart_service "$subdomain" "$port" "$manager"

            # If still down after restart, try port failover
            if ! check_service "$subdomain" "$port" "$path"; then
                log "Attempting port failover for $subdomain..."
                # Update nginx to use alternative port (would need nginx reload)
                # This is a placeholder for the failover logic
            fi
        fi
    done

    # Summary
    log "========================================"
    log "Health Check Complete"
    log "Total: ${#SERVICES[@]}, Failed: $failed_count"

    if [[ $failed_count -gt 0 ]]; then
        log "Failed services:$failed_services"

        # Send alert if threshold exceeded
        if [[ $failed_count -ge $ALERT_THRESHOLD ]]; then
            send_alert "$failed_count services are down:$failed_services"
        fi

        exit 1
    fi

    log "All services healthy ✓"
    exit 0
}

# Run
main "$@"
