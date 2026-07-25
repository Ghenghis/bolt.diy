#!/usr/bin/env powershell
#requires -Version 5.1
<#
.SYNOPSIS
    Complete Bolt.diy Setup - Local + VPS
.DESCRIPTION
    Configures both local Docker environment and VPS deployment for Bolt.diy
    Providers: MiniMax + DeepSeek
#>

[CmdletBinding()]
param(
    [string]$VPS_IP = "187.77.30.206",
    [string]$VPS_USER = "root",
    [string]$DOMAIN = "bolt.daveai.tech"
)

$ErrorActionPreference = "Stop"

# Configuration
$ProjectDir = "G:\Github\Bolt.DIY"
$DesktopPath = [Environment]::GetFolderPath("Desktop")

function Write-Header {
    param($Text)
    Write-Host "`n========================================" -ForegroundColor Cyan
    Write-Host "  $Text" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
}

function Write-Info { param($Message) Write-Host "[INFO] $Message" -ForegroundColor Yellow }
function Write-Success { param($Message) Write-Host "[SUCCESS] $Message" -ForegroundColor Green }
function Write-Error { param($Message) Write-Host "[ERROR] $Message" -ForegroundColor Red }

Clear-Host
Write-Header "Bolt.diy Complete Setup"
Write-Host "This script will configure:"
Write-Host "  1. Local Docker development environment"
Write-Host "  2. VPS deployment at https://${DOMAIN}"
Write-Host "  3. Desktop shortcuts for easy launching"
Write-Host ""

# Step 1: Check Prerequisites
Write-Header "Step 1: Checking Prerequisites"

$dockerAvailable = $false
try {
    $dockerInfo = docker version 2>$null
    if ($LASTEXITCODE -eq 0) {
        $dockerAvailable = $true
        Write-Success "Docker is installed and available"
    }
} catch {
    Write-Error "Docker is not installed"
    Write-Host "Please install Docker Desktop from: https://www.docker.com/products/docker-desktop"
    Write-Host ""
    $continue = Read-Host "Continue anyway? (y/n)"
    if ($continue -ne 'y') { exit 1 }
}

# Step 2: API Keys Configuration
Write-Header "Step 2: API Keys Configuration"
Write-Host "You need API keys for:"
Write-Host "  - DeepSeek (https://platform.deepseek.com/api_keys)"
Write-Host "  - MiniMax (https://www.minimaxi.com/user-center/basic-information/interface-key)"
Write-Host ""

$envFile = Join-Path $ProjectDir ".env"
$envVpsFile = Join-Path $ProjectDir ".env.vps"

# Check current .env status
$needsApiKeys = $true
if (Test-Path $envFile) {
    $envContent = Get-Content $envFile -Raw
    if ($envContent -notmatch "your_deepseek_api_key_here" -and
        $envContent -notmatch "your_minimax_api_key_here" -and
        $envContent -match "DEEPSEEK_API_KEY=[a-zA-Z0-9_-]+" -and
        $envContent -match "OPENAI_LIKE_API_KEY=[a-zA-Z0-9_-]+") {
        $needsApiKeys = $false
        Write-Success "API keys already configured in .env"
    }
}

if ($needsApiKeys) {
    Write-Info "Please enter your API keys:"
    Write-Host ""

    $deepseekKey = Read-Host "DeepSeek API Key (sk-...)" -AsSecureString
    $minimaxKey = Read-Host "MiniMax API Key" -AsSecureString

    # Convert secure strings
    $deepseekPlain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($deepseekKey))
    $minimaxPlain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($minimaxKey))

    # Update .env file
    $envContent = @"
# ======================================
# Bolt.diy Environment Configuration
# MiniMax + DeepSeek Only Setup
# ======================================

# ======================================
# AI PROVIDER API KEYS
# ======================================

# DeepSeek API
# Get your API key from: https://platform.deepseek.com/api_keys
DEEPSEEK_API_KEY=$deepseekPlain

# MiniMax API (via OpenAI-compatible endpoint)
# Get your API key from: https://www.minimaxi.com/user-center/basic-information/interface-key
OPENAI_LIKE_API_KEY=$minimaxPlain
OPENAI_LIKE_API_BASE_URL=https://api.minimaxi.chat/v1

# MiniMax Model Configuration
OPENAI_LIKE_API_MODELS=MiniMax-M2.7-highspeed:64000;MiniMax-Text-01:64000

# ======================================
# OPTIONAL CONFIGURATION
# ======================================
NODE_ENV=production
PORT=5173
VITE_LOG_LEVEL=info
DEFAULT_NUM_CTX=32768

# ======================================
# DOCKER SPECIFIC
# ======================================
RUNNING_IN_DOCKER=true
COMPOSE_PROFILES=production
"@

    Set-Content -Path $envFile -Value $envContent -Encoding UTF8
    Write-Success "API keys saved to .env"

    # Clear sensitive variables
    $deepseekPlain = $null
    $minimaxPlain = $null
    [GC]::Collect()
}

# Step 3: Create Desktop Shortcuts
Write-Header "Step 3: Creating Desktop Shortcuts"

# Create desktop shortcuts using WScript.Shell
try {
    $WshShell = New-Object -ComObject WScript.Shell

    # Local Development Shortcut
    $localShortcut = $WshShell.CreateShortcut("$DesktopPath\Bolt.diy (Local).lnk")
    $localShortcut.TargetPath = "powershell.exe"
    $localShortcut.Arguments = "-ExecutionPolicy Bypass -File `"$ProjectDir\Launch-BoltDIY.ps1`""
    $localShortcut.WorkingDirectory = $ProjectDir
    $localShortcut.Description = "Launch Bolt.diy locally with MiniMax and DeepSeek"
    $localShortcut.IconLocation = "powershell.exe,0"
    $localShortcut.Save()
    Write-Success "Created 'Bolt.diy (Local)' desktop shortcut"

    # VPS Deploy Shortcut
    $vpsShortcut = $WshShell.CreateShortcut("$DesktopPath\Bolt.diy (Deploy to VPS).lnk")
    $vpsShortcut.TargetPath = "powershell.exe"
    $vpsShortcut.Arguments = "-ExecutionPolicy Bypass -File `"$ProjectDir\Deploy-To-VPS.ps1`""
    $vpsShortcut.WorkingDirectory = $ProjectDir
    $vpsShortcut.Description = "Deploy Bolt.diy to VPS (${DOMAIN})"
    $vpsShortcut.IconLocation = "powershell.exe,0"
    $vpsShortcut.Save()
    Write-Success "Created 'Bolt.diy (Deploy to VPS)' desktop shortcut"

    # VPS URL Shortcut
    $urlShortcut = $WshShell.CreateShortcut("$DesktopPath\Bolt.diy (VPS - Online).url")
    $urlShortcut.TargetPath = "https://${DOMAIN}"
    $urlShortcut.Save()
    Write-Success "Created 'Bolt.diy (VPS - Online)' URL shortcut"

    [System.Runtime.Interopservices.Marshal]::ReleaseComObject($WshShell) | Out-Null
} catch {
    Write-Error "Failed to create desktop shortcuts: $_"
}

# Step 4: Docker Build (Local)
if ($dockerAvailable) {
    Write-Header "Step 4: Building Local Docker Image"
    Write-Info "This will build the Docker image for local development..."
    Write-Host ""

    $buildNow = Read-Host "Build Docker image now? (y/n)"
    if ($buildNow -eq 'y') {
        Set-Location $ProjectDir
        try {
            docker-compose -f docker-compose.minimax-deepseek.yaml build
            Write-Success "Docker image built successfully"
        } catch {
            Write-Error "Docker build failed: $_"
        }
    } else {
        Write-Info "Skipping Docker build (will happen on first launch)"
    }
} else {
    Write-Header "Step 4: Docker Not Available"
    Write-Error "Docker is not available. Please install Docker Desktop."
}

# Step 5: VPS Deployment Info
Write-Header "Step 5: VPS Deployment"
Write-Host "Your VPS is configured at:"
Write-Host "  IP: ${VPS_IP}"
Write-Host "  Domain: https://${DOMAIN}"
Write-Host ""
Write-Host "To deploy to VPS:"
Write-Host "  1. Double-click 'Bolt.diy (Deploy to VPS)' on desktop"
Write-Host "  2. Or run: .\Deploy-To-VPS.ps1"
Write-Host ""
Write-Host "VPS Prerequisites:"
Write-Host "  - Cloudflare DNS A record: bolt → ${VPS_IP}"
Write-Host "  - Cloudflare SSL Origin certificates uploaded to VPS"
Write-Host "  - SSH key access to root@${VPS_IP}"
Write-Host ""

$deployNow = Read-Host "Deploy to VPS now? (y/n)"
if ($deployNow -eq 'y') {
    Write-Info "Starting VPS deployment..."
    & "$ProjectDir\Deploy-To-VPS.ps1" -FirstDeploy
}

# Final Summary
Write-Header "Setup Complete!"
Write-Host ""
Write-Host "Local Development:"
Write-Host "  Shortcut: 'Bolt.diy (Local)' on Desktop"
Write-Host "  URL: http://localhost:5173"
Write-Host ""
Write-Host "VPS Production:"
Write-Host "  Shortcut: 'Bolt.diy (VPS - Online)' on Desktop"
Write-Host "  URL: https://${DOMAIN}"
Write-Host "  Deploy: 'Bolt.diy (Deploy to VPS)' on Desktop"
Write-Host ""
Write-Host "Documentation:"
Write-Host "  Local Setup: DOCKER_SETUP_README.md"
Write-Host "  VPS Setup: VPS_DEPLOYMENT_GUIDE.md"
Write-Host ""
Write-Success "Enjoy using Bolt.diy with MiniMax and DeepSeek!"
Write-Host ""

# Keep window open
Write-Host "Press any key to exit..." -ForegroundColor DarkGray
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
