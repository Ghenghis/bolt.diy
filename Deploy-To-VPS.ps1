#!/usr/bin/env powershell
#requires -Version 5.1
<#
.SYNOPSIS
    Deploy Bolt.diy from local machine to VPS
.DESCRIPTION
    Syncs local Bolt.diy code to VPS and runs deployment script
.NOTES
    VPS: 187.77.30.206 (DaveAI VPS)
    Domain: bolt.daveai.tech
#>

[CmdletBinding()]
param(
    [string]$VPS_IP = "187.77.30.206",
    [string]$VPS_USER = "root",
    [string]$DOMAIN = "bolt.daveai.tech",
    [string]$LOCAL_DIR = "G:\Github\Bolt.DIY",
    [string]$REMOTE_DIR = "/root/bolt.diy",
    [switch]$SkipBuild,
    [switch]$FirstDeploy
)

$ErrorActionPreference = "Stop"

# Colors
function Write-Info { param($Message) Write-Host $Message -ForegroundColor Cyan }
function Write-Success { param($Message) Write-Host $Message -ForegroundColor Green }
function Write-Warning { param($Message) Write-Host $Message -ForegroundColor Yellow }
function Write-Error { param($Message) Write-Host $Message -ForegroundColor Red }

Write-Info "========================================"
Write-Info "  Bolt.diy VPS Deployment"
Write-Info "  VPS: $VPS_IP"
Write-Info "  Domain: $DOMAIN"
Write-Info "========================================"
Write-Host ""

# Check if SSH is available
try {
    $sshVersion = ssh -V 2>&1
    Write-Success "SSH is available"
} catch {
    Write-Error "SSH is not installed or not in PATH"
    Write-Error "Please install OpenSSH or use manual deployment"
    exit 1
}

# Function to run SSH commands
function Invoke-SSHCommand {
    param(
        [string]$Command,
        [switch]$IgnoreError
    )

    try {
        $result = ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 "${VPS_USER}@${VPS_IP}" $Command 2>&1
        if ($LASTEXITCODE -ne 0 -and -not $IgnoreError) {
            Write-Error "SSH command failed: $Command"
            Write-Error $result
            return $false
        }
        return $result
    } catch {
        if (-not $IgnoreError) {
            Write-Error "SSH connection failed: $_"
            return $false
        }
        return $null
    }
}

# Check VPS connectivity
Write-Info "Checking VPS connectivity..."
$testConnection = Invoke-SSHCommand "echo 'Connected'" -IgnoreError
if (-not $testConnection) {
    Write-Error "Cannot connect to VPS at ${VPS_IP}"
    Write-Error "Please check:"
    Write-Error "  1. VPS IP address is correct"
    Write-Error "  2. SSH key is added to VPS"
    Write-Error "  3. VPS is running and accessible"
    exit 1
}
Write-Success "Connected to VPS"

# Create remote directory
Write-Info "Setting up remote directory..."
Invoke-SSHCommand "mkdir -p ${REMOTE_DIR}/deployment"

# Sync files to VPS
Write-Info "Syncing files to VPS..."

# Files to exclude from sync
$excludeParams = @(
    "-e", "node_modules",
    "-e", ".git",
    "-e", "build",
    "-e", "dist",
    "-e", "*.log",
    "-e", ".cache",
    "-e", "*.tmp"
)

# Use rsync if available, otherwise fallback to scp
try {
    $rsyncOutput = rsync --version 2>&1
    Write-Info "Using rsync for deployment..."

    # Sync with rsync (preserves permissions, faster)
    $rsyncArgs = @(
        "-avz", "--progress",
        "--exclude=node_modules",
        "--exclude=.git",
        "--exclude=build",
        "--exclude=dist",
        "--exclude=*.log",
        "${LOCAL_DIR}/"
        "${VPS_USER}@${VPS_IP}:${REMOTE_DIR}/"
    )

    & rsync @rsyncArgs
    if ($LASTEXITCODE -ne 0) {
        throw "rsync failed"
    }
} catch {
    Write-Warning "rsync not available or failed, using scp fallback..."

    # Create a temporary tar archive
    $tempDir = [System.IO.Path]::GetTempPath()
    $tarFile = Join-Path $tempDir "bolt-diy-deploy.tar.gz"

    # Create archive excluding certain directories
    Write-Info "Creating deployment archive..."
    Push-Location $LOCAL_DIR
    try {
        tar -czf $tarFile `
            --exclude='node_modules' `
            --exclude='.git' `
            --exclude='build' `
            --exclude='dist' `
            --exclude='*.log' `
            .
    } finally {
        Pop-Location
    }

    # Upload and extract
    Write-Info "Uploading archive..."
    scp $tarFile "${VPS_USER}@${VPS_IP}:${REMOTE_DIR}/"

    Write-Info "Extracting on VPS..."
    Invoke-SSHCommand "cd ${REMOTE_DIR} && tar -xzf bolt-diy-deploy.tar.gz && rm bolt-diy-deploy.tar.gz"

    # Clean up local archive
    Remove-Item $tarFile -ErrorAction SilentlyContinue
}

Write-Success "Files synced to VPS"

# Check if .env.vps exists on VPS, if not copy from local .env
Write-Info "Checking VPS environment configuration..."
$envExists = Invoke-SSHCommand "test -f ${REMOTE_DIR}/.env.vps && echo 'exists'" -IgnoreError

if (-not $envExists) {
    Write-Warning ".env.vps not found on VPS"

    # Check if local .env exists
    $localEnv = Join-Path $LOCAL_DIR ".env"
    if (Test-Path $localEnv) {
        Write-Info "Copying local .env to VPS as .env.vps..."
        scp $localEnv "${VPS_USER}@${VPS_IP}:${REMOTE_DIR}/.env.vps"
        Write-Warning "Please verify .env.vps on VPS has correct configuration!"
    } else {
        Write-Error "No .env file found locally either!"
        Write-Error "Please create .env with your API keys before deploying."
        exit 1
    }
} else {
    Write-Success "VPS environment file exists"
}

# Run deployment script on VPS
Write-Info "Running deployment on VPS..."
Write-Info "This may take 5-10 minutes for the first build..."
Write-Host ""

if ($FirstDeploy) {
    # For first deployment, run interactively
    ssh -t "${VPS_USER}@${VPS_IP}" "cd ${REMOTE_DIR} && chmod +x deployment/deploy-to-vps.sh && ./deployment/deploy-to-vps.sh"
} else {
    # For updates, run non-interactively
    $deployOutput = Invoke-SSHCommand "cd ${REMOTE_DIR} && chmod +x deployment/deploy-to-vps.sh && ./deployment/deploy-to-vps.sh 2>&1"
    Write-Host $deployOutput
}

if ($LASTEXITCODE -ne 0) {
    Write-Error "Deployment failed!"
    exit 1
}

Write-Host ""
Write-Success "========================================"
Write-Success "  Deployment Complete!"
Write-Success "========================================"
Write-Host ""
Write-Info "Bolt.diy is now running at:"
Write-Host "  https://${DOMAIN}" -ForegroundColor White
Write-Host ""
Write-Info "VPS SSH Access:"
Write-Host "  ssh ${VPS_USER}@${VPS_IP}" -ForegroundColor DarkGray
Write-Host ""
Write-Info "Useful Commands:"
Write-Host "  View logs:  ssh ${VPS_USER}@${VPS_IP} 'cd ${REMOTE_DIR} && docker-compose -f docker-compose.vps.yaml logs -f'" -ForegroundColor DarkGray
Write-Host "  Stop:       ssh ${VPS_USER}@${VPS_IP} 'cd ${REMOTE_DIR} && docker-compose -f docker-compose.vps.yaml down'" -ForegroundColor DarkGray
Write-Host "  Restart:    ssh ${VPS_USER}@${VPS_IP} 'cd ${REMOTE_DIR} && docker-compose -f docker-compose.vps.yaml restart'" -ForegroundColor DarkGray
Write-Host ""

# Open browser if deployment succeeded
$openBrowser = Read-Host "Open https://${DOMAIN} in browser? (y/n)"
if ($openBrowser -eq 'y' -or $openBrowser -eq 'Y') {
    Start-Process "https://${DOMAIN}"
}
