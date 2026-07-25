#!/usr/bin/env powershell
#requires -Version 5.1
<#
.SYNOPSIS
    Fix Bolt.diy VPS Deployment - Complete Setup
.DESCRIPTION
    1. Creates DNS record (manual step shown)
    2. Uploads SSL certificates to VPS
    3. Deploys Bolt.diy to VPS
    4. Verifies deployment
#>

[CmdletBinding()]
param(
    [string]$VPS_IP = "187.77.30.206",
    [string]$VPS_USER = "root",
    [string]$DOMAIN = "bolt.daveai.tech"
)

$ErrorActionPreference = "Stop"

function Write-Header($Text) {
    Write-Host "`n========================================" -ForegroundColor Cyan
    Write-Host "  $Text" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
}

function Write-Info($Message) { Write-Host "[INFO] $Message" -ForegroundColor Yellow }
function Write-Success($Message) { Write-Host "[SUCCESS] $Message" -ForegroundColor Green }
function Write-Error($Message) { Write-Host "[ERROR] $Message" -ForegroundColor Red }

Clear-Host
Write-Header "Bolt.diy VPS Deployment Fix"

# Step 1: Check SSH connectivity
Write-Header "Step 1: Testing SSH Connection"
try {
    $test = ssh -o ConnectTimeout=5 ${VPS_USER}@${VPS_IP} "echo 'SSH OK'" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Success "SSH connection successful"
    } else {
        Write-Error "SSH connection failed"
        exit 1
    }
} catch {
    Write-Error "Cannot connect to VPS: $_"
    exit 1
}

# Step 2: Create directory structure on VPS
Write-Header "Step 2: Creating VPS Directory Structure"
ssh ${VPS_USER}@${VPS_IP} @'
mkdir -p /root/bolt.diy
cd /root/bolt.diy
mkdir -p deployment
'@
Write-Success "Directory structure created"

# Step 3: Check for SSL certificates locally
Write-Header "Step 3: SSL Certificate Check"
Write-Info "You need Cloudflare Origin certificates"
Write-Host "`nCloudflare Dashboard > SSL/TLS > Origin Server > Create Certificate"
Write-Host "Download: cloudflare-origin.pem and cloudflare-origin.key"
Write-Host ""

$certPath = Read-Host "Enter path to cloudflare-origin.pem (or press Enter to skip)"
$keyPath = Read-Host "Enter path to cloudflare-origin.key (or press Enter to skip)"

if ($certPath -and $keyPath -and (Test-Path $certPath) -and (Test-Path $keyPath)) {
    Write-Info "Uploading SSL certificates to VPS..."
    ssh ${VPS_USER}@${VPS_IP} "mkdir -p /etc/nginx/ssl/daveai.tech"
    scp $certPath ${VPS_USER}@${VPS_IP}:/etc/nginx/ssl/daveai.tech/cloudflare-origin.pem
    scp $keyPath ${VPS_USER}@${VPS_IP}:/etc/nginx/ssl/daveai.tech/cloudflare-origin.key
    ssh ${VPS_USER}@${VPS_IP} "chmod 600 /etc/nginx/ssl/daveai.tech/cloudflare-origin.key"
    Write-Success "SSL certificates uploaded"
} else {
    Write-Error "SSL certificates not provided or not found"
    Write-Host "`nTo manually upload later:"
    Write-Host "  scp cloudflare-origin.pem root@187.77.30.206:/etc/nginx/ssl/daveai.tech/"
    Write-Host "  scp cloudflare-origin.key root@187.77.30.206:/etc/nginx/ssl/daveai.tech/"
}

# Step 4: Sync files to VPS
Write-Header "Step 4: Syncing Files to VPS"
$ProjectDir = "G:\Github\Bolt.DIY"

# Create a tar archive excluding certain directories
Write-Info "Creating deployment archive..."
$tempDir = [System.IO.Path]::GetTempPath()
$tarFile = Join-Path $tempDir "bolt-diy-deploy.tar.gz"

Push-Location $ProjectDir
try {
    # Use tar to create archive (available in Windows 10/11)
    & tar -czf $tarFile --exclude='node_modules' --exclude='.git' --exclude='build' --exclude='dist' --exclude='*.log' .
    if ($LASTEXITCODE -ne 0) {
        throw "tar command failed"
    }
    Write-Success "Archive created"
} finally {
    Pop-Location
}

# Upload archive
Write-Info "Uploading to VPS..."
scp $tarFile ${VPS_USER}@${VPS_IP}:/root/bolt.diy/

# Extract and cleanup
ssh ${VPS_USER}@${VPS_IP} @'
cd /root/bolt.diy
tar -xzf bolt-diy-deploy.tar.gz
rm bolt-diy-deploy.tar.gz
'@

# Cleanup local archive
Remove-Item $tarFile -ErrorAction SilentlyContinue
Write-Success "Files synced to VPS"

# Step 5: Create .env.vps on VPS
Write-Header "Step 5: Creating VPS Environment File"
$localEnv = Join-Path $ProjectDir ".env"
if (Test-Path $localEnv) {
    Write-Info "Copying local .env to VPS as .env.vps..."
    scp $localEnv ${VPS_USER}@${VPS_IP}:/root/bolt.diy/.env.vps
    Write-Success "Environment file created"
} else {
    Write-Error ".env file not found locally!"
    Write-Host "Create .env with your API keys first."
    exit 1
}

# Step 6: Run deployment script on VPS
Write-Header "Step 6: Running VPS Deployment"
Write-Info "This will install Docker, Nginx, and deploy Bolt.diy"
Write-Host ""

# Make script executable and run
ssh ${VPS_USER}@${VPS_IP} @'
cd /root/bolt.diy
chmod +x deployment/deploy-to-vps.sh
# Run deployment non-interactively for now
export DEBIAN_FRONTEND=noninteractive
./deployment/deploy-to-vps.sh 2>&1 | tee /tmp/deploy.log
'@

Write-Host ""
Write-Success "Deployment initiated on VPS"

# Step 7: Wait and verify
Write-Header "Step 7: Verifying Deployment"
Write-Info "Waiting for container to start (30 seconds)..."
Start-Sleep -Seconds 30

$healthCheck = ssh ${VPS_USER}@${VPS_IP} "docker ps | grep bolt-diy" 2>&1
if ($LASTEXITCODE -eq 0 -and $healthCheck -match "bolt-diy") {
    Write-Success "Container is running!"
} else {
    Write-Error "Container may not be running. Check logs:"
    Write-Host "  ssh root@187.77.30.206 'docker-compose -f /root/bolt.diy/docker-compose.vps.yaml logs'"
}

# Step 8: Final Summary
Write-Header "Deployment Status"
Write-Host ""
Write-Host "Local Development:" -ForegroundColor Cyan
Write-Host "  URL: http://localhost:5173" -ForegroundColor White
Write-Host "  Launch: .\Launch-BoltDIY.ps1" -ForegroundColor White
Write-Host ""
Write-Host "VPS Production:" -ForegroundColor Cyan
Write-Host "  URL: https://bolt.daveai.tech" -ForegroundColor White
Write-Host "  VPS: 187.77.30.206" -ForegroundColor White
Write-Host ""
Write-Host "CRITICAL - Cloudflare DNS Setup Required:" -ForegroundColor Red
Write-Host "  1. Login to Cloudflare Dashboard" -ForegroundColor Yellow
Write-Host "  2. Select daveai.tech domain" -ForegroundColor Yellow
Write-Host "  3. Go to DNS > Records" -ForegroundColor Yellow
Write-Host "  4. Add A record:" -ForegroundColor Yellow
Write-Host "     - Type: A" -ForegroundColor White
Write-Host "     - Name: bolt" -ForegroundColor White
Write-Host "     - IPv4: 187.77.30.206" -ForegroundColor White
Write-Host "     - Proxy: Enabled (orange cloud)" -ForegroundColor White
Write-Host ""
Write-Host "SSL/TLS Settings:" -ForegroundColor Yellow
Write-Host "  - Mode: Full (strict)" -ForegroundColor White
Write-Host "  - Always Use HTTPS: ON" -ForegroundColor White
Write-Host ""
Write-Success "Setup complete! Add the DNS record to make the site accessible."
Write-Host ""

# Open browser to test
$testUrl = Read-Host "Open https://bolt.daveai.tech to test? (y/n)"
if ($testUrl -eq 'y') {
    Start-Process "https://bolt.daveai.tech"
}
