# Auto-start Bolt.DIY dev server with dynamic port selection
$ErrorActionPreference = 'Stop'

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Bolt.DIY Dev Server Auto-Start" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Use port manager to find and allocate port
$port = & "$PSScriptRoot\port-manager.ps1" -Action Allocate -ServiceName "bolt.diy"
if (-not $port) {
    Write-Host "ERROR: Could not allocate port" -ForegroundColor Red
    exit 1
}

Write-Host "Selected port: $port" -ForegroundColor Green
Write-Host ""

# Kill any existing processes on this port
$existing = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Cleaning up existing process on port $port..." -ForegroundColor Yellow
    Stop-Process -Id $existing.OwningProcess -Force -ErrorAction SilentlyContinue
    Start-Sleep 2
}

# Save port for reference
$port | Out-File -FilePath "$PSScriptRoot\..\.port" -Force

# Set environment
$env:NODE_ENV = 'development'
$env:PORT = $port

Write-Host "Starting dev server..." -ForegroundColor Cyan
Write-Host "Local URL: http://localhost:$port/" -ForegroundColor Green
Write-Host ""

# Start server
cd "$PSScriptRoot\.."
pnpm dev

# On exit, release the port
& "$PSScriptRoot\port-manager.ps1" -Action Release -ServiceName "bolt.diy"
