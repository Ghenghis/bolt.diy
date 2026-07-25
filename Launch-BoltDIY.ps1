#!/usr/bin/env powershell
#requires -Version 5.1
<#
.SYNOPSIS
    Launch Bolt.diy in Docker with MiniMax and DeepSeek providers
.DESCRIPTION
    Builds and starts the Bolt.diy Docker container configured for MiniMax and DeepSeek APIs
.NOTES
    File Name      : Launch-BoltDIY.ps1
    Author         : Bolt.diy Setup
    Prerequisite   : Docker Desktop must be installed and running
#>

[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

# Configuration
$ProjectDir = "G:\Github\Bolt.DIY"
$DockerComposeFile = "docker-compose.minimax-deepseek.yaml"
$ContainerName = "bolt-diy"
$Port = 5173
$Url = "http://localhost:$Port"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Bolt.diy Docker Launcher" -ForegroundColor Cyan
Write-Host "  Providers: MiniMax + DeepSeek" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Check if Docker is running
Write-Host "Checking Docker status..." -ForegroundColor Yellow
try {
    $dockerInfo = docker info 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Docker is not running. Please start Docker Desktop first."
        exit 1
    }
} catch {
    Write-Error "Docker is not installed or not accessible. Please install Docker Desktop."
    exit 1
}
Write-Host "Docker is running!" -ForegroundColor Green
Write-Host ""

# Change to project directory
Set-Location -Path $ProjectDir
Write-Host "Working directory: $ProjectDir" -ForegroundColor DarkGray

# Check if .env file exists with actual API keys
Write-Host "Checking API configuration..." -ForegroundColor Yellow
$envFile = Join-Path $ProjectDir ".env"
if (-not (Test-Path $envFile)) {
    Write-Error ".env file not found. Please configure your API keys first."
    exit 1
}

$envContent = Get-Content $envFile -Raw
$hasDeepSeek = $envContent -notmatch "your_deepseek_api_key_here" -and $envContent -match "DEEPSEEK_API_KEY=[a-zA-Z0-9_-]+"
$hasMiniMax = $envContent -notmatch "your_minimax_api_key_here" -and $envContent -match "OPENAI_LIKE_API_KEY=[a-zA-Z0-9_-]+"

if (-not $hasDeepSeek -and -not $hasMiniMax) {
    Write-Warning "API keys appear to be placeholders. Please update .env with your actual API keys:"
    Write-Host "  - DeepSeek: https://platform.deepseek.com/api_keys" -ForegroundColor Yellow
    Write-Host "  - MiniMax: https://www.minimaxi.com/user-center/basic-information/interface-key" -ForegroundColor Yellow
    Write-Host ""
}

# Build and start the container
Write-Host "Building and starting Bolt.diy container..." -ForegroundColor Yellow
Write-Host "This may take a few minutes for the first build..." -ForegroundColor DarkGray
Write-Host ""

try {
    docker-compose -f $DockerComposeFile up -d --build
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed with exit code $LASTEXITCODE"
    }
} catch {
    Write-Error "Failed to build/start container: $_"
    exit 1
}

Write-Host "Container started successfully!" -ForegroundColor Green
Write-Host ""

# Wait for container to be healthy
Write-Host "Waiting for container to be ready..." -ForegroundColor Yellow
$maxAttempts = 30
$attempt = 0
$healthy = $false

while ($attempt -lt $maxAttempts) {
    $attempt++
    Start-Sleep -Seconds 2

    try {
        $health = docker inspect --format='{{.State.Health.Status}}' $ContainerName 2>$null
        if ($health -eq "healthy") {
            $healthy = $true
            break
        }
    } catch {
        # Container might not be ready yet
    }

    Write-Host "  Checking... ($attempt/$maxAttempts)" -ForegroundColor DarkGray
}

if (-not $healthy) {
    Write-Warning "Container health check timed out, but the container may still be starting..."
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host "  Bolt.diy is ready!" -ForegroundColor Green
Write-Host "  URL: $Url" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green
Write-Host ""

# Launch browser
Write-Host "Opening browser..." -ForegroundColor Yellow
Start-Process $Url

# Show container status
Write-Host ""
Write-Host "Container Status:" -ForegroundColor Cyan
docker ps --filter "name=$ContainerName" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

Write-Host ""
Write-Host "To stop the container, run:" -ForegroundColor DarkGray
Write-Host "  docker-compose -f $DockerComposeFile down" -ForegroundColor White
Write-Host ""
Write-Host "To view logs:" -ForegroundColor DarkGray
Write-Host "  docker-compose -f $DockerComposeFile logs -f" -ForegroundColor White
Write-Host ""

# Keep window open
Write-Host "Press any key to exit..." -ForegroundColor DarkGray
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
