# DaveAI Unified Port Manager
# Works on Windows (local dev) and Linux (VPS)
# Usage: .\port-manager.ps1 [Check|Allocate|Release|List] [ServiceName] [PreferredPort]

param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('Check', 'Allocate', 'Release', 'List', 'Find')]
    [string]$Action,

    [string]$ServiceName,
    [int]$PreferredPort,
    [switch]$VpsMode
)

# Configuration
$LocalRegistryPath = "$PSScriptRoot\..\.port-registry.json"
$VpsRegistryPath = "/opt/daveai/port-registry.json"
$PreferredPorts = @(7129, 8392, 9471, 5831, 6912, 4821, 3892, 5847, 8391, 9284, 10234, 11729)

# Determine registry path
$RegistryPath = if ($VpsMode) { $VpsRegistryPath } else { $LocalRegistryPath }

function Initialize-Registry {
    if (-not (Test-Path $RegistryPath)) {
        $dir = Split-Path $RegistryPath -Parent
        if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        @{ ports = @{}; next_dynamic = 49152; last_updated = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss") } | ConvertTo-Json | Set-Content $RegistryPath
    }
}

function Get-PortStatus {
    param([int]$Port)
    $inUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($inUse) {
        $process = Get-Process -Id $inUse[0].OwningProcess -ErrorAction SilentlyContinue
        [PSCustomObject]@{
            Port = $Port
            Status = 'IN_USE'
            ProcessId = $inUse[0].OwningProcess
            ProcessName = $process.ProcessName
        }
    } else {
        [PSCustomObject]@{ Port = $Port; Status = 'AVAILABLE' }
    }
}

function Find-AvailablePort {
    # Try preferred ports first
    foreach ($port in $PreferredPorts | Get-Random -Count $PreferredPorts.Count) {
        $status = Get-PortStatus $port
        if ($status.Status -eq 'AVAILABLE') { return $port }
    }

    # Fall back to dynamic range
    $registry = Get-Content $RegistryPath | ConvertFrom-Json
    $startPort = [int]$registry.next_dynamic
    if ($startPort -lt 49152) { $startPort = 49152 }

    for ($port = $startPort; $port -le 65535; $port++) {
        $status = Get-PortStatus $port
        if ($status.Status -eq 'AVAILABLE') { return $port }
    }

    throw "No available ports found!"
}

function Allocate-Port {
    param([string]$Service, [int]$RequestedPort)
    Initialize-Registry

    $registry = Get-Content $RegistryPath | ConvertFrom-Json

    # Check if service already has allocation
    if ($registry.ports.$Service) {
        $existingPort = $registry.ports.$Service.port
        Write-Host "Service '$Service' already has port $existingPort allocated" -ForegroundColor Yellow
        return $existingPort
    }

    # Find port
    $port = if ($RequestedPort) {
        $status = Get-PortStatus $RequestedPort
        if ($status.Status -eq 'IN_USE') {
            Write-Warning "Port $RequestedPort is in use by $($status.ProcessName) (PID: $($status.ProcessId))"
            Write-Host "Finding alternative port..." -ForegroundColor Cyan
            Find-AvailablePort
        } else { $RequestedPort }
    } else {
        Find-AvailablePort
    }

    # Allocate
    $registry.ports | Add-Member -NotePropertyName $Service -NotePropertyValue @{
        port = $port
        allocated = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss")
        pid = $null
    } -Force

    # Update next dynamic if needed
    if ($port -ge $registry.next_dynamic -and $port -lt 65535) {
        $registry.next_dynamic = $port + 1
    }

    $registry.last_updated = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss")
    $registry | ConvertTo-Json | Set-Content $RegistryPath

    Write-Host "Allocated port $port for service '$Service'" -ForegroundColor Green
    return $port
}

function Release-Port {
    param([string]$Service)
    Initialize-Registry

    $registry = Get-Content $RegistryPath | ConvertFrom-Json

    if ($registry.ports.$Service) {
        $port = $registry.ports.$Service.port
        $registry.ports.PSObject.Properties.Remove($Service)
        $registry.last_updated = (Get-Date -Format "yyyy-MM-ddTHH:mm:ss")
        $registry | ConvertTo-Json | Set-Content $RegistryPath

        Write-Host "Released port $port from service '$Service'" -ForegroundColor Green
    } else {
        Write-Warning "Service '$Service' not found in registry"
    }
}

function Get-PortList {
    Initialize-Registry

    $registry = Get-Content $RegistryPath | ConvertFrom-Json

    Write-Host "`n=== Port Allocations ===" -ForegroundColor Cyan
    Write-Host "Registry: $RegistryPath" -ForegroundColor Gray
    Write-Host "Last Updated: $($registry.last_updated)" -ForegroundColor Gray
    Write-Host ""

    if ($registry.ports.PSObject.Properties.Count -eq 0) {
        Write-Host "No ports allocated" -ForegroundColor Yellow
    } else {
        $registry.ports.PSObject.Properties | ForEach-Object {
            $proc = if ($_.Value.pid) { " (PID: $($_.Value.pid))" } else { "" }
            Write-Host "  $($_.Name): port $($_.Value.port)$proc (allocated: $($_.Value.allocated))"
        }
    }

    Write-Host "`nNext dynamic port: $($registry.next_dynamic)" -ForegroundColor Gray
}

# Main
switch ($Action) {
    'Check' {
        if (-not $PreferredPort) { throw "Port number required for Check action" }
        $status = Get-PortStatus $PreferredPort
        Write-Host "Port $($status.Port): $($status.Status)" -ForegroundColor $(if($status.Status -eq 'AVAILABLE'){'Green'}else{'Red'})
        if ($status.Status -eq 'IN_USE') {
            Write-Host "  Process: $($status.ProcessName) (PID: $($status.ProcessId))"
        }
    }
    'Allocate' {
        if (-not $ServiceName) { throw "ServiceName required for Allocate action" }
        Allocate-Port $ServiceName $PreferredPort
    }
    'Release' {
        if (-not $ServiceName) { throw "ServiceName required for Release action" }
        Release-Port $ServiceName
    }
    'List' {
        Get-PortList
    }
    'Find' {
        $port = Find-AvailablePort
        Write-Host "Available port found: $port" -ForegroundColor Green
        return $port
    }
}
