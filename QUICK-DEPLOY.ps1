#!/usr/bin/env powershell
# Quick non-interactive deployment to VPS
$VPS_IP = "187.77.30.206"
$VPS_USER = "root"
$ProjectDir = "G:\Github\Bolt.DIY"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Quick VPS Deployment" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# 1. Create and upload archive
Write-Host "`n[1/4] Creating deployment archive..." -ForegroundColor Yellow
$tempFile = "$env:TEMP\bolt-deploy-$(Get-Date -Format 'yyyyMMdd-HHmmss').tar.gz"
Push-Location $ProjectDir
try {
    tar -czf $tempFile --exclude='node_modules' --exclude='.git' --exclude='build' --exclude='dist' --exclude='*.log' .
    Write-Host "Archive created: $tempFile" -ForegroundColor Green
} finally {
    Pop-Location
}

# 2. Upload to VPS
Write-Host "`n[2/4] Uploading to VPS..." -ForegroundColor Yellow
ssh ${VPS_USER}@${VPS_IP} "mkdir -p /root/bolt.diy && rm -rf /root/bolt.diy/*" 2>$null
scp $tempFile "${VPS_USER}@${VPS_IP}:/root/bolt.diy/archive.tar.gz"

# 3. Extract and setup
Write-Host "`n[3/4] Setting up on VPS..." -ForegroundColor Yellow
ssh ${VPS_USER}@${VPS_IP} @'
cd /root/bolt.diy
tar -xzf archive.tar.gz
rm archive.tar.gz
# Create .env.vps if .env exists
if [ -f .env ]; then
    cp .env .env.vps
fi
'@

# 4. Run deployment
Write-Host "`n[4/4] Running deployment script..." -ForegroundColor Yellow
Write-Host "This will install Docker, Nginx, and start Bolt.diy" -ForegroundColor Yellow
Write-Host "(This may take 5-10 minutes...)" -ForegroundColor DarkGray

ssh ${VPS_USER}@${VPS_IP} @'
export DEBIAN_FRONTEND=noninteractive
cd /root/bolt.diy
chmod +x deployment/deploy-to-vps.sh
./deployment/deploy-to-vps.sh 2>&1 | tee /tmp/bolt-deploy.log
'@

# Cleanup
Remove-Item $tempFile -ErrorAction SilentlyContinue

# Check status
Write-Host "`n========================================" -ForegroundColor Green
Write-Host "  Deployment Complete!" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green

$containerStatus = ssh ${VPS_USER}@${VPS_IP} "docker ps --filter 'name=bolt-diy' --format 'table {{.Names}}\t{{.Status}}'" 2>&1
Write-Host "`nContainer Status:" -ForegroundColor Cyan
Write-Host $containerStatus

Write-Host "`nIMPORTANT - YOU MUST DO THIS MANUALLY:" -ForegroundColor Red
Write-Host "1. Go to Cloudflare Dashboard > DNS > Records" -ForegroundColor Yellow
Write-Host "2. Add A record:" -ForegroundColor White
Write-Host "   Name: bolt" -ForegroundColor White
Write-Host "   IP: 187.77.30.206" -ForegroundColor White
Write-Host "   Proxy: Enabled (orange cloud)" -ForegroundColor White
Write-Host "3. Go to SSL/TLS > Overview" -ForegroundColor Yellow
Write-Host "4. Set SSL mode to: Full (strict)" -ForegroundColor White
Write-Host "`nThen wait 5-10 minutes and test: https://bolt.daveai.tech" -ForegroundColor Yellow
