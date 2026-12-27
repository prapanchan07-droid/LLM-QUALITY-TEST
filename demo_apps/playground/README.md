# Demo Bot Playground

Chat with your own local copies of all four demo bots (`mock_app`, `rag_bot`, `multilingual_bot`, `agent_bot`) in the browser without touching the running demo.

## Start and stop

```powershell
.\demo_apps\start_playground.ps1
```

Open **http://127.0.0.1:8020**.

To stop only the playground and its four bot copies:

```powershell
.\demo_apps\stop_playground.ps1
```

## Ports
- Playground page: `http://127.0.0.1:8020`
- `mock_app`: `http://127.0.0.1:9001`
- `rag_bot`: `http://127.0.0.1:9002`
- `multilingual_bot`: `http://127.0.0.1:9003`
- `agent_bot`: `http://127.0.0.1:9004`

## Safety & cost
- Listens on `127.0.0.1` only.
- Generates random test keys in memory only; the browser never sees a key.
- Never reads, prints, or changes `.env`.
- Clears `GEMINI_API_KEY` for `rag_bot` and `multilingual_bot` so no AI calls are ever made.
- Shows bot replies as plain text (`textContent`), never as HTML.
