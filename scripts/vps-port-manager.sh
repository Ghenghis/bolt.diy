#!/bin/bash
# DaveAI VPS Port Manager
# Usage: ./vps-port-manager.sh [check|allocate|release|list] [service-name] [port]

REGISTRY_FILE="/opt/daveai/port-registry.json"
NGINX_CONF="/etc/nginx/conf.d/"

# Ensure registry exists
init_registry() {
    if [ ! -f "$REGISTRY_FILE" ]; then
        mkdir -p "$(dirname $REGISTRY_FILE)"
        echo '{"ports":{},"next_dynamic":10000}' > "$REGISTRY_FILE"
    fi
}

# Check if port is in use
check_port() {
    local port=$1
    if ss -tuln | grep -q ":$port "; then
        echo "Port $port: IN USE"
        ss -tuln | grep ":$port "
        return 1
    else
        echo "Port $port: AVAILABLE"
        return 0
    fi
}

# Allocate port for service
allocate_port() {
    local service=$1
    local preferred_port=$2

    init_registry

    # Check if service already has port
    local existing=$(jq -r ".ports[\"$service\"].port // empty" "$REGISTRY_FILE")
    if [ -n "$existing" ]; then
        echo "Service '$service' already allocated port $existing"
        return 0
    fi

    # Try preferred port first
    if [ -n "$preferred_port" ]; then
        if ! ss -tuln | grep -q ":$preferred_port "; then
            # Port available, allocate it
            jq ".ports[\"$service\"] = {\"port\": $preferred_port, \"allocated\": \"$(date -Iseconds)\"}" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
            mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"
            echo "Allocated port $preferred_port for service '$service'"
            return 0
        fi
    fi

    # Find next available dynamic port
    local next_port=$(jq -r '.next_dynamic' "$REGISTRY_FILE")
    while true; do
        if ! ss -tuln | grep -q ":$next_port "; then
            # Port available
            jq ".ports[\"$service\"] = {\"port\": $next_port, \"allocated\": \"$(date -Iseconds)\"} | .next_dynamic = $((next_port + 1))" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
            mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"
            echo "Allocated dynamic port $next_port for service '$service'"
            return 0
        fi
        next_port=$((next_port + 1))
        if [ $next_port -gt 65535 ]; then
            echo "ERROR: No available ports!"
            return 1
        fi
    done
}

# Release port
release_port() {
    local service=$1
    init_registry

    local port=$(jq -r ".ports[\"$service\"].port // empty" "$REGISTRY_FILE")
    if [ -n "$port" ]; then
        jq "del(.ports[\"$service\"])" "$REGISTRY_FILE" > "${REGISTRY_FILE}.tmp"
        mv "${REGISTRY_FILE}.tmp" "$REGISTRY_FILE"
        echo "Released port $port from service '$service'"
    else
        echo "Service '$service' not found in registry"
    fi
}

# List all allocations
list_ports() {
    init_registry
    echo "=== DaveAI VPS Port Allocations ==="
    jq -r '.ports | to_entries[] | "\(.key): port \(.value.port) (allocated: \(.value.allocated))"' "$REGISTRY_FILE"
    echo ""
    echo "Next dynamic port: $(jq -r '.next_dynamic' "$REGISTRY_FILE")"
}

# Main command handler
case "$1" in
    check)
        check_port "$2"
        ;;
    allocate)
        allocate_port "$2" "$3"
        ;;
    release)
        release_port "$2"
        ;;
    list)
        list_ports
        ;;
    *)
        echo "Usage: $0 [check|allocate|release|list] [service-name] [port]"
        echo ""
        echo "Examples:"
        echo "  $0 check 8080                    # Check if port 8080 is available"
        echo "  $0 allocate myapp 8080          # Allocate port 8080 for 'myapp'"
        echo "  $0 allocate myapp               # Auto-allocate dynamic port for 'myapp'"
        echo "  $0 release myapp                # Release 'myapp' port allocation"
        echo "  $0 list                         # List all port allocations"
        ;;
esac
