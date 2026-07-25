#!/usr/bin/env powershell
#requires -Version 5.1
<#
.SYNOPSIS
    Creates a desktop shortcut for Bolt.diy Docker launcher
.DESCRIPTION
    Creates a Windows desktop shortcut (.lnk) that launches Bolt.diy in Docker
#>

[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

# Configuration
$ProjectDir = "G:\Github\Bolt.DIY"
$LaunchScript = Join-Path $ProjectDir "Launch-BoltDIY.ps1"
$IconPath = Join-Path $ProjectDir "icons\icon.ico"

# Find PowerShell executable
$PowerShellPath = (Get-Command powershell).Source
if (-not $PowerShellPath) {
    $PowerShellPath = "C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
}

# Get Desktop path
$DesktopPath = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopPath "Bolt.diy (Docker).lnk"

Write-Host "Creating Bolt.diy desktop shortcut..." -ForegroundColor Cyan
Write-Host ""

# Check if launch script exists
if (-not (Test-Path $LaunchScript)) {
    Write-Error "Launch script not found: $LaunchScript"
    exit 1
}

# Create the shortcut
try {
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut($ShortcutPath)

    # Set target to PowerShell with the launch script
    $Shortcut.TargetPath = $PowerShellPath
    $Shortcut.Arguments = "-ExecutionPolicy Bypass -File `"$LaunchScript`""
    $Shortcut.WorkingDirectory = $ProjectDir
    $Shortcut.Description = "Launch Bolt.diy with MiniMax and DeepSeek providers (Docker)"

    # Try to use custom icon if available, otherwise use PowerShell icon
    if (Test-Path $IconPath) {
        $Shortcut.IconLocation = $IconPath
        Write-Host "Using custom icon: $IconPath" -ForegroundColor Green
    } else {
        # Use PowerShell icon
        $Shortcut.IconLocation = "$PowerShellPath,0"
        Write-Host "Using PowerShell icon (custom icon not found)" -ForegroundColor Yellow
    }

    # Set window style to normal (1 = normal, 3 = maximized, 7 = minimized)
    $Shortcut.WindowStyle = 1

    $Shortcut.Save()

    Write-Host "Shortcut created successfully!" -ForegroundColor Green
    Write-Host "Location: $ShortcutPath" -ForegroundColor White
    Write-Host ""
    Write-Host "You can now launch Bolt.diy by double-clicking the desktop shortcut." -ForegroundColor Cyan

} catch {
    Write-Error "Failed to create shortcut: $_"
    exit 1
}
