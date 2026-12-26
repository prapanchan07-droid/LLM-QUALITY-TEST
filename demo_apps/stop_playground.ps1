# Stops only the playground processes started by demo_apps/start_playground.ps1.
# Never touches the main demo on ports 8001, 8010, or 5173.
$ErrorActionPreference = "Continue"
$PidFile = Join-Path $env:TEMP "qe_playground_pids.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "No playground PID file found ($PidFile). Nothing to stop."
    exit 0
}

$data = Get-Content $PidFile -Raw | ConvertFrom-Json
$entries = @(
    @{ Name = "playground";       Pid = $data.playground_pid },
    @{ Name = "college_bot";      Pid = $data.college_pid },
    @{ Name = "agent_bot";        Pid = $data.agent_pid },
    @{ Name = "multilingual_bot"; Pid = $data.multi_pid },
    @{ Name = "rag_bot";          Pid = $data.rag_pid },
    @{ Name = "mock_app";         Pid = $data.mock_pid }
)

foreach ($entry in $entries) {
    if ($entry.Pid) {
        $proc = Get-Process -Id $entry.Pid -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Host "Stopping $($entry.Name) (PID $($entry.Pid)) ..."
            cmd /c "taskkill /T /PID $($entry.Pid) /F >nul 2>&1"
        } else {
            Write-Host "$($entry.Name) (PID $($entry.Pid)) is already stopped."
        }
    }
}

Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "Done."
