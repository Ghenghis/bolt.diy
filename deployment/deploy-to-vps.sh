#!/bin/bash
# Bolt.diy VPS Deployment Script
# Run this on the VPS (187.77.30.206) to deploy Bolt.diy
# Usage: ./deploy-to-vps.sh

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
VPS_IP="187.77.30.206"
DOMAIN="bolt.daveai.tech"
APP_DIR="/root/bolt.diy"
GITHUB_REPO="https://github.com/stackblitz-labs/bolt.diy.git"
NETWORK_NAME="nginx-network"

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  Bolt.diy VPS Deployment${NC}"
echo -e "${BLUE}  Domain: ${DOMAIN}${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Please run as root (use sudo)${NC}"
    exit 1
fi

# Function to print status
print_status() {
    echo -e "${YELLOW}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check prerequisites
print_status "Checking prerequisites..."

# Check Docker
if ! command -v docker &> /dev/null; then
    print_error "Docker is not installed. Installing Docker..."
    curl -fsSL https://get.docker.com -o get-docker.sh
    sh get-docker.sh
    systemctl enable docker
    systemctl start docker
    rm get-docker.sh
    print_success "Docker installed"
else
    print_success "Docker is installed ($(docker --version))"
fi

# Check Docker Compose
if ! command -v docker-compose &> /dev/null; then
    print_error "Docker Compose is not installed. Installing..."
    curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
    chmod +x /usr/local/bin/docker-compose
    print_success "Docker Compose installed"
else
    print_success "Docker Compose is installed ($(docker-compose --version))"
fi

# Check Nginx
if ! command -v nginx &> /dev/null; then
    print_error "Nginx is not installed. Installing..."
    apt-get update
    apt-get install -y nginx
    systemctl enable nginx
    systemctl start nginx
    print_success "Nginx installed"
else
    print_success "Nginx is installed"
fi

# Create nginx network if it doesn't exist
print_status "Setting up Docker network..."
if ! docker network inspect ${NETWORK_NAME} &> /dev/null; then
    docker network create ${NETWORK_NAME}
    print_success "Created nginx-network"
else
    print_success "nginx-network already exists"
fi

# Setup application directory
print_status "Setting up application directory..."
if [ ! -d "$APP_DIR" ]; then
    mkdir -p "$APP_DIR"
    print_success "Created application directory: $APP_DIR"
else
    print_status "Application directory exists: $APP_DIR"
fi

cd "$APP_DIR"

# Clone or update repository
print_status "Setting up Bolt.diy code..."
if [ ! -d ".git" ]; then
    git clone --depth 1 "$GITHUB_REPO" .
    print_success "Cloned Bolt.diy repository"
else
    print_status "Updating existing repository..."
    git fetch origin
    git reset --hard origin/main
    print_success "Updated to latest version"
fi

# Check for .env.vps file
print_status "Checking environment configuration..."
if [ ! -f ".env.vps" ]; then
    if [ -f ".env.vps.example" ]; then
        cp .env.vps.example .env.vps
        print_error "Please edit .env.vps and add your API keys before continuing!"
        echo ""
        echo -e "${YELLOW}Required API Keys:${NC}"
        echo "  - DEEPSEEK_API_KEY (from https://platform.deepseek.com/api_keys)"
        echo "  - OPENAI_LIKE_API_KEY (MiniMax from https://www.minimaxi.com/)"
        echo "  - POSTGRES_PASSWORD (generate a secure password)"
        echo ""
        echo "After adding your API keys, run this script again."
        exit 1
    else
        print_error ".env.vps.example not found!"
        exit 1
    fi
else
    # Check if API keys are still placeholders
    if grep -q "your_deepseek_api_key_here\|your_minimax_api_key_here" .env.vps; then
        print_error "API keys in .env.vps are still placeholders!"
        echo "Please edit .env.vps and add your actual API keys."
        exit 1
    fi
    print_success "Environment file configured"
fi

# Setup nginx configuration
print_status "Configuring Nginx..."
NGINX_CONF="/etc/nginx/conf.d/${DOMAIN}.conf"
NGINX_SSL_DIR="/etc/nginx/ssl/daveai.tech"

# Create SSL directory if it doesn't exist
mkdir -p "$NGINX_SSL_DIR"

# Check if SSL certificates exist
if [ ! -f "$NGINX_SSL_DIR/cloudflare-origin.pem" ] || [ ! -f "$NGINX_SSL_DIR/cloudflare-origin.key" ]; then
    print_error "SSL certificates not found in $NGINX_SSL_DIR"
    echo "Please upload your Cloudflare Origin certificates:"
    echo "  - cloudflare-origin.pem (certificate)"
    echo "  - cloudflare-origin.key (private key)"
    echo ""
    echo "You can get these from Cloudflare Dashboard > SSL/TLS > Origin Server"
    exit 1
fi

# Copy nginx configuration
if [ -f "deployment/nginx-${DOMAIN}.conf" ]; then
    cp "deployment/nginx-${DOMAIN}.conf" "$NGINX_CONF"
    print_success "Nginx configuration installed"
else
    print_error "Nginx configuration template not found!"
    exit 1
fi

# Test nginx configuration
print_status "Testing Nginx configuration..."
if nginx -t; then
    print_success "Nginx configuration is valid"
    systemctl reload nginx
else
    print_error "Nginx configuration test failed!"
    exit 1
fi

# Build and start containers
print_status "Building and starting Bolt.diy containers..."
docker-compose -f docker-compose.vps.yaml down 2>/dev/null || true
docker-compose -f docker-compose.vps.yaml pull
docker-compose -f docker-compose.vps.yaml build --no-cache
docker-compose -f docker-compose.vps.yaml up -d

# Wait for containers to be healthy
print_status "Waiting for containers to be healthy..."
sleep 10

MAX_RETRIES=30
RETRY=0
while [ $RETRY -lt $MAX_RETRIES ]; do
    if docker ps | grep -q "bolt-diy-vps.*healthy"; then
        print_success "Bolt.diy is healthy and running!"
        break
    fi
    RETRY=$((RETRY + 1))
    echo "  Checking... ($RETRY/$MAX_RETRIES)"
    sleep 5
done

if [ $RETRY -eq $MAX_RETRIES ]; then
    print_error "Container health check timed out"
    echo "Checking container logs..."
    docker-compose -f docker-compose.vps.yaml logs --tail=50
    exit 1
fi

# Final status
echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Deployment Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "${BLUE}Application URL:${NC} https://${DOMAIN}"
echo -e "${BLUE}VPS IP:${NC} ${VPS_IP}"
echo ""
echo -e "${YELLOW}Useful Commands:${NC}"
echo "  View logs:        docker-compose -f docker-compose.vps.yaml logs -f"
echo "  Stop:             docker-compose -f docker-compose.vps.yaml down"
echo "  Restart:          docker-compose -f docker-compose.vps.yaml restart"
echo "  Update:           ./deploy-to-vps.sh"
echo ""
echo -e "${YELLOW}Data Persistence:${NC}"
echo "  Projects are stored in Docker volumes and persist across restarts"
echo "  Volumes: bolt-diy-projects, bolt-diy-data, bolt-diy-postgres"
echo ""
