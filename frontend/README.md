# LLM Quality Engineering Dashboard

React + Vite + TypeScript dashboard skeleton for viewing evaluation runs and inspecting per-case results.

## Install

```bash
cd frontend
npm ci
```

## Run in mock mode (no backend required)

PowerShell:

```powershell
$env:VITE_USE_MOCK = "true"
npm run dev
```

Bash / Git Bash:

```bash
VITE_USE_MOCK=true npm run dev
```

Mock mode serves realistic sample data from `src/mocks/data.ts`, including one completed run with 10 results (with errors and varied latencies).

## Run against the live backend

Set `VITE_API_URL=/api`: the client calls the dashboard's own address, and the dev server passes `/api/...` to the API on `127.0.0.1`, without the `/api`. The API's port is `QE_API_PORT` (default `8010`; read from the shell, not from a `.env` file). `demo_apps/start_demo.ps1` sets both. This also works in a browser that may reach only the dashboard's port, such as the one built into the Claude desktop app.

PowerShell:

```powershell
$env:VITE_USE_MOCK = "false"
$env:VITE_API_URL = "/api"
npm run dev
```

Bash / Git Bash:

```bash
VITE_USE_MOCK=false VITE_API_URL=/api npm run dev
```

A full address works as before, without the proxy: `VITE_API_URL=http://127.0.0.1:8010`. The browser then calls the API itself. Without `VITE_API_URL` the client calls `http://127.0.0.1:8000`.

No API keys are required or stored in the frontend.

## Test and build

```bash
npm test
npm run build
```
