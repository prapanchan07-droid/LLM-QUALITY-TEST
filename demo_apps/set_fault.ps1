# Switches a mock_app fault on or off. Never prints MOCK_APP_TEST_KEY.
param(
    [string]$Fault = "",
    [switch]$Clear,
    [int]$MockPort = 8001
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RepoRoot ".env"

$testKey = $env:MOCK_APP_TEST_KEY
if (-not $testKey -and (Test-Path $EnvFile)) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.StartsWith("MOCK_APP_TEST_KEY=")) {
            $testKey = $line.Split("=", 2)[1].Trim().Trim('"').Trim("'")
        }
    }
}

if (-not $testKey) {
    Write-Host "ERROR: MOCK_APP_TEST_KEY is missing in .env." -ForegroundColor Red
    exit 1
}

$faults = @()
if (-not $Clear -and $Fault) {
    $faults = @($Fault.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

$body = @{ faults = $faults } | ConvertTo-Json
$headers = @{
    Authorization = "Bearer $testKey"
    "Content-Type" = "application/json"
}

try {
    $resp = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$MockPort/admin/faults" -Headers $headers -Body $body -TimeoutSec 10
    if ($resp.faults.Count -eq 0) {
        Write-Host "mock_app faults cleared (healthy mode)." -ForegroundColor Green
    } else {
        Write-Host "mock_app active faults: $($resp.faults -join ', ')" -ForegroundColor Yellow
    }
} catch {
    Write-Host "ERROR: Could not update mock_app faults on port $MockPort. Is mock_app running?" -ForegroundColor Red
    exit 1
}
