# Find available port for Bolt.DIY dev server
$preferredPorts = @(7129, 8392, 9471, 5831, 6912, 4821, 3892, 5847, 8391, 9284)
$foundPort = $null

foreach ($port in $preferredPorts) {
    $inUse = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $inUse) {
        $foundPort = $port
        break
    }
}

# If no preferred port available, find random high port
if (-not $foundPort) {
    $random = New-Object System.Random
    for ($i = 0; $i -lt 20; $i++) {
        $testPort = $random.Next(49152, 65535)
        $inUse = Get-NetTCPConnection -LocalPort $testPort -State Listen -ErrorAction SilentlyContinue
        if (-not $inUse) {
            $foundPort = $testPort
            break
        }
    }
}

if ($foundPort) {
    Write-Output $foundPort
    exit 0
} else {
    Write-Error "Could not find available port"
    exit 1
}
