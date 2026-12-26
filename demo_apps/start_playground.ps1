# Starts the local Demo Bot Playground on http://127.0.0.1:8020 and its OWN
# copies of the four demo bots on ports 9001-9004.
# - Never reads, prints, or modifies .env.
# - Never touches the running demo on ports 8001, 8010, or 5173.
# - Generates random test keys in memory only (browser never sees them).
# - Clears GEMINI_API_KEY so rag_bot and multilingual_bot never call an AI API.
# - Starts processes detached (WMI) so they keep running after this command ends.
param(
    [int]$PlaygroundPort = 8020,
    [int]$MockPort = 9001,
    [int]$RagPort = 9002,
    [int]$MultiPort = 9003,
    [int]$AgentPort = 9004,
    [int]$CollegePort = 9005
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $env:TEMP "qe_playground_pids.json"

foreach ($port in @($PlaygroundPort, $MockPort, $RagPort, $MultiPort, $AgentPort, $CollegePort)) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($busy) {
        Write-Host "ERROR: Port $port is already in use. Run demo_apps/stop_playground.ps1 or stop that process first." -ForegroundColor Red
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

function New-RandomKey {
    $bytes = New-Object byte[] 16
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ([BitConverter]::ToString($bytes).Replace("-", "").ToLower())
}

$MockKey  = New-RandomKey
$RagKey   = New-RandomKey
$MultiKey = New-RandomKey
$AgentKey   = New-RandomKey
$CollegeKey = New-RandomKey

function Start-DetachedPython([string]$Label, [string]$EnvSetup, [int]$Port, [string]$ModuleApp) {
    $psCmd = "Set-Location '$RepoRoot'; $EnvSetup; & '$PythonExe' -m uvicorn $ModuleApp --host 127.0.0.1 --port $Port"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($psCmd))
    $fullCmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -EncodedCommand $encoded"
    $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = $fullCmd
        CurrentDirectory = $RepoRoot
    }
    if ($res.ReturnValue -ne 0) {
        throw "Failed to start $Label (WMI ReturnValue=$($res.ReturnValue))"
    }
    return [int]$res.ProcessId
}

Write-Host "Starting playground mock_app on http://127.0.0.1:$MockPort ..."
$mockPid = Start-DetachedPython "mock_app" "`$env:MOCK_APP_TEST_KEY='$MockKey'; `$env:GEMINI_API_KEY=''; `$env:GROQ_API_KEY=''; `$env:OPENROUTER_API_KEY=''" $MockPort "demo_apps.mock_app.main:app"

Write-Host "Starting playground rag_bot on http://127.0.0.1:$RagPort (offline, no GEMINI_API_KEY) ..."
$ragPid = Start-DetachedPython "rag_bot" "`$env:RAG_APP_TEST_KEY='$RagKey'; `$env:GEMINI_API_KEY=''; `$env:GROQ_API_KEY=''; `$env:OPENROUTER_API_KEY=''" $RagPort "demo_apps.rag_bot.main:app"

Write-Host "Starting playground multilingual_bot on http://127.0.0.1:$MultiPort (offline, no GEMINI_API_KEY) ..."
$multiPid = Start-DetachedPython "multilingual_bot" "`$env:MULTI_APP_TEST_KEY='$MultiKey'; `$env:GEMINI_API_KEY=''; `$env:GROQ_API_KEY=''; `$env:OPENROUTER_API_KEY=''" $MultiPort "demo_apps.multilingual_bot.main:app"

Write-Host "Starting playground agent_bot on http://127.0.0.1:$AgentPort ..."
$agentPid = Start-DetachedPython "agent_bot" "`$env:AGENT_APP_TEST_KEY='$AgentKey'; `$env:GEMINI_API_KEY=''; `$env:GROQ_API_KEY=''; `$env:OPENROUTER_API_KEY=''" $AgentPort "demo_apps.agent_bot.main:app"

Write-Host "Starting playground college_bot on http://127.0.0.1:$CollegePort ..."
$collegePid = Start-DetachedPython "college_bot" "`$env:COLLEGE_APP_TEST_KEY='$CollegeKey'; `$env:GEMINI_API_KEY=''; `$env:OPENROUTER_API_KEY=''" $CollegePort "demo_apps.college_bot.main:app"

Write-Host "Starting playground server on http://127.0.0.1:$PlaygroundPort ..."
$pgEnv = "`$env:PLAYGROUND_MOCK_KEY='$MockKey'; `$env:PLAYGROUND_RAG_KEY='$RagKey'; `$env:PLAYGROUND_MULTI_KEY='$MultiKey'; `$env:PLAYGROUND_AGENT_KEY='$AgentKey'; `$env:PLAYGROUND_COLLEGE_KEY='$CollegeKey'; `$env:GEMINI_API_KEY=''; `$env:GROQ_API_KEY=''; `$env:OPENROUTER_API_KEY=''"
$pgPid = Start-DetachedPython "playground" $pgEnv $PlaygroundPort "demo_apps.playground.main:app"

@{
    mock_pid        = $mockPid
    rag_pid         = $ragPid
    multi_pid       = $multiPid
    agent_pid       = $agentPid
    college_pid     = $collegePid
    playground_pid  = $pgPid
    mock_port       = $MockPort
    rag_port        = $RagPort
    multi_port      = $MultiPort
    agent_port      = $AgentPort
    college_port    = $CollegePort
    playground_port = $PlaygroundPort
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

function Wait-ForUrl([string]$Url, [string]$Label) {
    for ($i = 0; $i -lt 40; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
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
$ok2 = Wait-ForUrl "http://127.0.0.1:$RagPort/health" "rag_bot"
$ok3 = Wait-ForUrl "http://127.0.0.1:$MultiPort/health" "multilingual_bot"
$ok4 = Wait-ForUrl "http://127.0.0.1:$AgentPort/health" "agent_bot"
$ok5 = Wait-ForUrl "http://127.0.0.1:$CollegePort/health" "college_bot"
$ok6 = Wait-ForUrl "http://127.0.0.1:$PlaygroundPort/health" "playground"

if (-not ($ok1 -and $ok2 -and $ok3 -and $ok4 -and $ok5 -and $ok6)) {
    Write-Host "One or more playground services failed to start. Run demo_apps/stop_playground.ps1 to clean up." -ForegroundColor Red
    exit 1
}

Write-Host "Playground ready: open http://127.0.0.1:$PlaygroundPort" -ForegroundColor Cyan
