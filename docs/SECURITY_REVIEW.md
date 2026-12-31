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

## Round 2 (2026-12-31)

Tried again with made-up passwords, keys and addresses. Nothing was sent to a real server.

### Fixed

| Problem | How it was shown | Fix |
|---|---|---|
| A database password with an unencoded space, `%` or `@` was written to the server log, and `scripts/apply_migration.py` printed it on screen. libpq quotes what it cannot read | Made-up addresses: the error held the password or a part of it | The address is checked first. A bad one is not used, and the message says what to percent-encode without quoting anything |
| Two unusual IPv6 ranges counted as public: the old site-local `fec0::/10` and the documentation range `3fff::/20` | `is_public("fec0::1")` was true | Both are refused |

### Tried and held

- **Another user's data:** every route, including those added since round 1, is tried with another user's ids (`tests/test_access.py`, which fails if a new route is not listed). Facts, cases and corrections are looked up under their parent.
- **Another website in your browser:** refused by its `Host` and `Origin`, so a DNS name that turns to 127.0.0.1 gets nothing.
- **Keys:** not in reply errors, connection test results or provider errors. A key with a line break is named as such without being shown.
- **Exports:** the HTML report escapes outside text, and no CSV cell starts a formula.

### Not fixed

- With debug logging turned on by hand, the HTTP library records a key that holds a line break or ends in a space. Nothing in the platform turns debug logging on.
- The items under "Not fixed" above still hold.
