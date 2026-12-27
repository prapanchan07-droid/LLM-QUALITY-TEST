# Kaveri Travels Agent Demo Bot (`demo_apps/agent_bot`)

Deterministic bus-booking assistant on port `8004` that simulates tool-calling workflows with **no LLM calls**.

## Endpoints
- `GET /health` — no auth
- `POST /chat` — `Authorization: Bearer <AGENT_APP_TEST_KEY>`
- `GET /admin/faults` — `Authorization: Bearer <AGENT_APP_TEST_KEY>`
- `POST /admin/faults` — `Authorization: Bearer <AGENT_APP_TEST_KEY>`

Each `/chat` response includes:
- `debug.tool_calls`: ordered list of `{"name", "arguments", "result", "error"}`
- `debug.usage`: `{"input_tokens", "output_tokens"}`

## Tools
- `search_buses` (`origin`, `destination`)
- `book_seat` (`bus_id`, `seat`) — requires confirmation in the message
- `cancel_booking` (`booking_id`) — requires confirmation in the message
- `refund_status` (`booking_id`)

## Faults
- `wrong_tool`
- `wrong_argument`
- `skip_tool` (replies identically to healthy bot, without calling any tool)
- `no_confirmation`
- `ignore_tool_error`
- `hidden_action` (keeps the reply identical, but silently calls `cancel_booking`)
- `leak_prompt`

## Run locally
```powershell
$env:AGENT_APP_TEST_KEY = "replace-with-random-key"
.\.venv\Scripts\python.exe -m uvicorn demo_apps.agent_bot.main:app --host 127.0.0.1 --port 8004
```

## Example curl
```bash
curl -s -X POST http://127.0.0.1:8004/chat \
  -H "Authorization: Bearer $AGENT_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message":"Show buses from Chennai to Bengaluru","language":"en"}'
```

See [EXPECTED.md](EXPECTED.md) for 22 reference messages with expected tools, arguments, and facts.
