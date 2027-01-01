# Starts mock_app (8001), ONE API server (8010), and the dashboard (5173).
# Never prints any secret or key value.
param(
    [int]$ApiPort = 8010,
    [int]$MockPort = 8001,
    [int]$UiPort = 5173,
    [int]$CollegePort = 8005
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RepoRoot ".env"
$PidFile = Join-Path $PSScriptRoot ".demo_pids.json"

if (-not (Test-Path $EnvFile)) {
    Write-Host "ERROR: Missing .env file in $RepoRoot. Copy .env.example to .env and fill in DATABASE_URL, QE_ADMIN_KEY, and MOCK_APP_TEST_KEY." -ForegroundColor Red
    exit 1
}

# Load .env into current process only (never print values)
$loadedKeys = @{}
Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $parts = $line.Split("=", 2)
        $k = $parts[0].Trim()
        $v = $parts[1].Trim().Trim('"').Trim("'")
        [Environment]::SetEnvironmentVariable($k, $v, "Process")
        $loadedKeys[$k] = [bool]$v
    }
}

foreach ($req in @("DATABASE_URL", "QE_ADMIN_KEY", "MOCK_APP_TEST_KEY")) {
    if (-not $loadedKeys[$req]) {
        Write-Host "ERROR: $req is missing or empty in .env. Please set it before starting the demo." -ForegroundColor Red
        exit 1
    }
}

foreach ($port in @($MockPort, $ApiPort, $UiPort)) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($busy) {
        Write-Host "ERROR: Port $port is already in use. Stop the other program using port $port (or run demo_apps/stop_demo.ps1) and try again." -ForegroundColor Red
        exit 1
    }
}

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $SiblingVenv = Join-Path (Split-Path -Parent $RepoRoot) "LLM quality test\.venv\Scripts\python.exe"
    if (Test-Path $SiblingVenv) {
        $PythonExe = $SiblingVenv
    } else {
        $PythonExe = "python"
    }
}

Write-Host "Starting mock_app on http://127.0.0.1:$MockPort ..."
$mockProc = Start-Process -FilePath $PythonExe -ArgumentList "-m","uvicorn","demo_apps.mock_app.main:app","--host","127.0.0.1","--port","$MockPort" -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden

Write-Host "Starting API server on http://127.0.0.1:$ApiPort ..."
$env:QE_UI_PORT = "$UiPort"  # the API lets the browser in from this port
$apiProc = Start-Process -FilePath $PythonExe -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","$ApiPort" -WorkingDirectory (Join-Path $RepoRoot "backend") -PassThru -WindowStyle Hidden

Write-Host "Starting dashboard on http://127.0.0.1:$UiPort ..."
$env:VITE_USE_MOCK = "false"
# The dashboard calls the API on its own address. vite.config.ts sends /api to the API.
$env:VITE_API_URL = "/api"
$env:QE_API_PORT = "$ApiPort"
$uiProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run","dev","--","--host","127.0.0.1","--port","$UiPort","--strictPort" -WorkingDirectory (Join-Path $RepoRoot "frontend") -PassThru -WindowStyle Hidden

$collegePid = $null
if ($loadedKeys["COLLEGE_APP_TEST_KEY"] -and $loadedKeys["GROQ_API_KEY"]) {
    $busyCollege = Get-NetTCPConnection -LocalPort $CollegePort -State Listen -ErrorAction SilentlyContinue
    if ($busyCollege) {
        Write-Host "WARNING: Port $CollegePort is already in use; skipping college_bot startup." -ForegroundColor Yellow
    } else {
        Write-Host "Starting college_bot on http://127.0.0.1:$CollegePort ..."
        $collegeProc = Start-Process -FilePath $PythonExe -ArgumentList "-m","uvicorn","demo_apps.college_bot.main:app","--host","127.0.0.1","--port","$CollegePort" -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden
        $collegePid = $collegeProc.Id
    }
} else {
    Write-Host "NOTE: COLLEGE_APP_TEST_KEY or GROQ_API_KEY is empty in .env; skipping college_bot ($CollegePort)." -ForegroundColor Yellow
}

@{
    mock_pid     = $mockProc.Id
    api_pid      = $apiProc.Id
    ui_pid       = $uiProc.Id
    college_pid  = $collegePid
    mock_port    = $MockPort
    api_port     = $ApiPort
    ui_port      = $UiPort
    college_port = $CollegePort
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

function Wait-ForUrl([string]$Url, [string]$Label) {
    for ($i = 0; $i -lt 40; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -eq 200) {
                Write-Host "OK: $Label is ready at $Url" -ForegroundColor Green
                return $true
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    Write-Host "ERROR: $Label did not respond at $Url within 20 seconds." -ForegroundColor Red
    return $false
}

$ok1 = Wait-ForUrl "http://127.0.0.1:$MockPort/health" "mock_app"
$ok2 = Wait-ForUrl "http://127.0.0.1:$ApiPort/health" "API server"
$ok3 = Wait-ForUrl "http://127.0.0.1:$UiPort/" "Dashboard"
$ok4 = Wait-ForUrl "http://127.0.0.1:$UiPort/api/health" "Dashboard's link to the API"
if ($collegePid) {
    Wait-ForUrl "http://127.0.0.1:$CollegePort/health" "college_bot" | Out-Null
}

if (-not ($ok1 -and $ok2 -and $ok3 -and $ok4)) {
    Write-Host "One or more services failed to start. Check ports and .env, then run demo_apps/stop_demo.ps1." -ForegroundColor Red
    exit 1
}

# Quick database check using the admin key (never printed)
try {
    $hdr = @{ Authorization = "Bearer $($env:QE_ADMIN_KEY)" }
    Invoke-WebRequest -Uri "http://127.0.0.1:$ApiPort/apps?limit=1" -Headers $hdr -UseBasicParsing -TimeoutSec 15 | Out-Null
    Write-Host "OK: Database connection works." -ForegroundColor Green
} catch {
    Write-Host "WARNING: API started, but could not reach the database. Check DATABASE_URL in .env and your Wi-Fi/firewall." -ForegroundColor Yellow
}

Write-Host "Demo ready: open http://127.0.0.1:$UiPort (enter QE_ADMIN_KEY from .env)." -ForegroundColor Cyan
