# Security review of the backend (2026-12-29)

Done by reading the code and by trying each attack against it, with made-up keys, a fake database and no network. It is not a penetration test by another person.

## Fixed

| Problem | How it was shown | Fix |
|---|---|---|
| Repository analysis did not mask six forms of secret: a Bearer token in a README command, a storage account key, Slack and Discord webhooks, a Telegram bot token, a key in a web address | `find_secrets` returned nothing for each | They are masked. Placeholders such as `<token>` or `YOUR_API_KEY` stay |
| With no sign-in, a web page of another site could send a POST without a body to the API on the same computer (for example "continue run" or "delete key"). It needed the record's random id and could not read the answer. With `QE_ADMIN_KEY` set it was already refused | A POST with `Origin: https://evil.example` reached the route | A request whose page is not on this computer is refused |
| A deeply nested JSON file crashed the import with a server error | A 400 KB file | Refused with a message |

## Tried and held

- **Between users:** every route is checked for another user's ids, in the path, the query and the body (`tests/test_access.py`). No request field names a record under another name. Users who are not the operator cannot use the AI features or name a server variable as their key.
- **App keys:** stored with AES-256-GCM, bound to the app, never returned; removed from replies, errors and settings.
- **Private addresses:** 20 forms of loopback, private, link-local, cloud metadata, mapped and NAT64 addresses are refused, and the connection goes to the address that was checked.
- **Imports:** size and record limits; a Word file with an entity bomb or a DOCTYPE is refused.
- **AI providers:** every path (judge, Claude judge, suite generation, profile draft, repository AI step) needs the permission switch in that request.
- **Logs:** fixed messages and error type names. Request values are not repeated in validation errors.

## Not fixed, for the owner to know

- A password written in a sentence ("the admin password is ...") is not masked. The AI step warns about such lines and sends nothing without confirmation.
- Secrets that have no known form and no telling name can still be sent by the repository AI step (already recorded for T59).
- The API sets no limit on the size of a request body. This matters only if it is hosted for other people.
- With sign-in off, any program on this computer can use the API unless `QE_ADMIN_KEY` is set.

## Not tested

A real Supabase project, a real network with DNS rebinding, TLS, the hosted setup, the dashboard's own code, and the dependencies for known vulnerabilities.
