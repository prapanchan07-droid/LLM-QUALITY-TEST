# Stops only the demo processes started by demo_apps/start_demo.ps1.
$ErrorActionPreference = "SilentlyContinue"
$PidFile = Join-Path $PSScriptRoot ".demo_pids.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "No .demo_pids.json found — nothing to stop."
    exit 0
}

$data = Get-Content $PidFile -Raw | ConvertFrom-Json
foreach ($entry in @(
    @{ Name = "Dashboard"; Pid = $data.ui_pid },
    @{ Name = "API server"; Pid = $data.api_pid },
    @{ Name = "mock_app"; Pid = $data.mock_pid },
    @{ Name = "college_bot"; Pid = $data.college_pid }
)) {
    if ($entry.Pid) {
        $proc = Get-Process -Id $entry.Pid -ErrorAction SilentlyContinue
        if ($proc) {
            # Stop the process tree so child node.exe (Vite) launched via npm.cmd exits cleanly too.
            cmd /c "taskkill /T /PID $($entry.Pid) /F >nul 2>&1"
            Write-Host "Stopped $($entry.Name) (PID $($entry.Pid))."
        } else {
            Write-Host "$($entry.Name) (PID $($entry.Pid)) is already stopped."
        }
    }
}

Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "Done."
