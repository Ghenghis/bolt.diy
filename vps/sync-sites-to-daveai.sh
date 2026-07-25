#!/bin/bash
# Sync all subdomains to DaveAI Sites panel
# This script registers all 22 subdomains with the DaveAI system

set -e

SITES_CONFIG="/opt/daveai/daveai-sites-config.json"
DAVEAI_API="http://127.0.0.1:8888"
NGINX_CONF="/etc/nginx/conf.d/daveai-subdomains.conf"

# Color output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

echo -e "${CYAN}========================================${NC}"
echo -e "${CYAN}  Syncing Sites to DaveAI${NC}"
echo -e "${CYAN}========================================${NC}"
echo ""

# Check if sites config exists
if [ ! -f "$SITES_CONFIG" ]; then
    echo -e "${YELLOW}Sites config not found at $SITES_CONFIG${NC}"
    echo "Please ensure daveai-sites-config.json is deployed to /opt/daveai/"
    exit 1
fi

# Count sites
total_sites=$(jq '.sites | length' "$SITES_CONFIG")
echo -e "Found ${GREEN}$total_sites${NC} sites in configuration"
echo ""

# Function to register site with DaveAI API (if available)
register_site_api() {
    local site="$1"
    local name=$(echo "$site" | jq -r '.name')
    local domain=$(echo "$site" | jq -r '.domain')
    local url=$(echo "$site" | jq -r '.url')
    local status=$(echo "$site" | jq -r '.status')

    echo -e "  ${CYAN}→${NC} $name ($domain) [$status]"

    # Try to register with DaveAI API
    curl -s -X POST "$DAVEAI_API/api/sites" \
        -H "Content-Type: application/json" \
        -d "$site" 2>/dev/null || true
}

# Sync each site
echo "Registering sites with DaveAI..."
jq -c '.sites[]' "$SITES_CONFIG" | while read site; do
    register_site_api "$site"
done

echo ""
echo -e "${CYAN}Updating nginx configuration...${NC}"

# Reload nginx
if nginx -t; then
    systemctl reload nginx
    echo -e "${GREEN}✓ Nginx reloaded${NC}"
else
    echo -e "${YELLOW}⚠ Nginx config test failed${NC}"
fi

echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Site Sync Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

# List all sites by category
echo "Sites by category:"
jq -r '
  .sites | group_by(.category) |
  .[] |
  "\n\(.[0].category):" +
  (. | map("  - \(.icon) \(.name) (\(.domain))") | join("\n"))
' "$SITES_CONFIG"

echo ""
echo "Next steps:"
echo "1. Deploy services: sudo ./deploy-all-services.sh"
echo "2. Verify health: ./health-check.sh"
echo "3. Refresh DaveAI UI to see new sites"
