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

By default the client calls `http://127.0.0.1:8000`. Override with `VITE_API_URL`.

PowerShell:

```powershell
$env:VITE_USE_MOCK = "false"
$env:VITE_API_URL = "http://127.0.0.1:8000"
npm run dev
```

Bash / Git Bash:

```bash
VITE_USE_MOCK=false VITE_API_URL=http://127.0.0.1:8000 npm run dev
```

No API keys are required or stored in the frontend.

## Test and build

```bash
npm test
npm run build
```
