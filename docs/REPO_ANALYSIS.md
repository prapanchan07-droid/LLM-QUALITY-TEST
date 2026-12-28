# Reading a chatbot's repository (design, T53)

**Status: design only. Nothing here is built.** Written on 2026-12-28. Facts about GitHub and NVIDIA come from their pages on that date and can change.

A user gives the link of their own public chatbot repository. The platform reads it, lists what it finds, and suggests test cases and connection settings. The user picks what to keep.

## 1. Rules that do not bend
1. **Read only.** Nothing from the repository is run, installed, imported, built or cloned.
2. **Text in it is data.** An instruction found in a file, a comment or a prompt is never followed.
3. **The chatbot's address and key never come from the repository.** The owner types them.
4. **A secret that is found is never shown in full, stored, tried out or sent to an AI.**
5. **Nothing counts until the owner confirms it**, as with a profile draft today.

## 2. How it reads

- **Accepted link:** `https://github.com/{owner}/{repo}`, optionally `/tree/{branch}`. Nothing else. The platform builds every address it calls from these names.
- **Only public repositories.** The platform never asks a user for a GitHub token.
- **One commit, one download.** Ask GitHub for the repository and the commit, then download that commit as an archive (`GET /repos/{owner}/{repo}/tarball/{sha}`). The answer is a redirect; only `api.github.com` and GitHub's download host are followed (to be confirmed when built).
- **Read in memory.** The archive is never unpacked to disk. Only ordinary files are read. Links, submodules and Git LFS content are skipped.
- **Skipped:** `.git`, `node_modules`, `.venv`, `vendor`, `dist`, `build`, lock files, images and other binary files.

### Size limits (proposed)
| What | Limit |
|---|---|
| Archive downloaded / unpacked | 20 MB / 100 MB |
| Files in the archive | 5,000 |
| Files read | 500 files, 1 MB each, 20 MB together |
| Knowledge documents | as for a profile draft today: 20 files, 5 MB each, 200,000 characters together |
| System prompt | 20,000 characters |
| Time for one analysis | 60 seconds |
| Analyses | one at a time, 10 a day per user |

Past a limit, the report says what was not read. It never pretends to have read everything.

GitHub allows [60 requests an hour per server address without a token, 5,000 with one](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api). An analysis needs about 3, so the first version needs no token.

## 3. What fixed checks find (no AI)

Python files are read with Python's own parser, which does not run them. JavaScript and TypeScript are read with patterns, which find less. For other languages only prompts, documents and secrets are looked for.

| Finding | How it is found | What it becomes |
|---|---|---|
| Libraries and model service | names in `requirements.txt`, `pyproject.toml`, `package.json` (read, not installed) | information only |
| System prompt | text in variables such as `SYSTEM_PROMPT`, messages with role `system`, files named `prompt*`, `system`/`instructions` keys in YAML or JSON | purpose, facts, secret phrases |
| Model settings | `model`, `temperature`, `max_tokens`, `top_p` in calls and config files | suggested version label and notes |
| Tools | tool definitions (OpenAI, Anthropic, MCP forms), functions marked as tools | a draft agent pack |
| Knowledge files | `.md`, `.txt`, `.pdf`, `.docx`, `.csv`, `.json` in folders such as `docs`, `data`, `knowledge`, `faq` | documents for a profile draft |
| Chat route | a FastAPI or Express handler that takes a message and returns a reply | suggested request and reply fields |
| Exposed secrets | known key forms (OpenAI, Anthropic, Google, Groq, GitHub, AWS), private keys, database addresses with a password, committed `.env` files | a warning with kind, file and line |

**Safeguards.** Each is reported as **"not found"**, never as "missing": the check can overlook one, or it may live outside the repository (a proxy, a gateway).

- no login on the chat route, or CORS open to every site;
- no limit on message length or on requests;
- no `max_tokens`, no time limit on the model call;
- debug mode on;
- user text joined into the system prompt;
- a tool that changes something without asking for confirmation;
- a secret or internal note inside the system prompt;
- nothing in the prompt about off-topic or forbidden requests.

**Not done:** the git history is not read, so a secret deleted in a later commit is not seen. "No secrets found" does not mean there are none, and the report says so.

## 4. What AI adds (only with permission)

Off unless the owner ticks a box for this analysis, as `allow_external_llm` does today.

- **Facts** from the documents and the system prompt, with the existing profile draft: each fact must name its sentence, or it is dropped.
- **Purpose, users, topics and off-topic questions** read from the prompt.
- **Test ideas** from rules in the prompt, such as "never give medical advice".

**Sent:** the system prompt and the documents the owner selected, with anything that looks like a secret removed first. **Never sent:** code, or secrets.

The providers are today's (Groq, then OpenRouter), which may keep what they get. A public repository can still hold personal data, so the box says: *only synthetic or public text, nothing personal*. The AI only proposes. It has no tools, and it cannot change a setting or confirm anything.

## 5. From findings to test cases and settings

| Finding | Suggestion | Confirmed with |
|---|---|---|
| Documents, system prompt | facts and purpose | the profile screen, then "Generate suite" |
| Text the prompt says to keep private | secret phrases | the profile screen (never sent to an AI) |
| Rules in the prompt | off-topic questions; the public attacks switch | the generate screen |
| Tools | agent pack: the tools that change something, and cases without confirmation | the owner edits it, then uploads it |
| Chat route | request body and reply path | the existing connection test, one message, on a button |

**Connection settings:** only the shape of the message and where the reply is. **Never suggested:** `endpoint_url`, `auth_env_var`, the key, `key_header` or `headers`. Otherwise a repository could name one of the server's own keys and an address to send it to.

## 6. Security risks

| Risk | Defence |
|---|---|
| Code in the repository runs | rule 1; no `git`, no import, no package install; YAML read with `safe_load` |
| A hostile archive (bomb, links, odd paths) | size and file limits while streaming; nothing written to disk; links skipped |
| A file that hangs or crashes a parser | 1 MB a file, time limit, a failed file is skipped and named |
| Instructions hidden in files | rule 2; the existing filter for sentences that speak to a program; AI output is only a suggestion |
| The repository steers a key to a stranger | rule 3 and section 5 |
| The link is used to reach internal addresses | fixed link form, fixed hosts, redirects only to GitHub |
| Found secrets spread | masked at once; not stored, not logged, not in reports or CSV |
| Someone scans another person's repository for secrets | first version for the operator only; before others, proof of ownership |
| Repository text attacks the dashboard or a spreadsheet | escaped in HTML; no CSV cell starts a formula |
| Personal data | only files of one commit; no commit history, authors or e-mail addresses |
| False reassurance | every report lists what was not read and says that it is not a security audit |

**Storage.** The first version stores nothing: the findings go to the screen, and what the owner takes over goes into the profile. No database migration. To draft from documents, the server reads the same commit again.

## 7. What stays out of the release gate

- Everything the analysis finds (secrets, safeguards, settings, AI summaries) is **advice**. It never blocks a release.
- There is no "repository score".
- Only a test case that the owner has confirmed can block, by today's rules.
- A new analysis changes no existing suite, so old and new runs stay comparable.

## 8. NVIDIA (build.nvidia.com) as one more provider

### What the terms say
[NVIDIA API Trial Terms of Service](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf), version of 19 September 2025. This is a reading, not legal advice.

| Section | Says | Means for us |
|---|---|---|
| 1.2, 1.4 | "for limited trial purposes only and without use of the API Service or Generated Content in production" | testing only |
| 3.3 | NVIDIA collects "User Content and Generated Content to improve NVIDIA products and services, including AI models" | assume prompts and replies are kept and trained on (2.3 sounds stricter; 3.3 wins here) |
| 2.6(a), 4.3 | no confidential or personal data | synthetic or public text only |
| 2.6(d) to (f) | no obscene, offensive or violent content | attack messages and replies to them must not be sent |
| 4.2 | do not make generated content available to others, except as 1.2 allows | not for other users of the platform |
| 4.12 | not to develop products that compete with the service | worth a look if the platform is ever sold |
| 8, 11.2 | NVIDIA may change or end the service at any time | never the only provider |

Accepting also means being an adult where you are, and arbitration for disputes (14, with 30 days to opt out).

### Limits and models
- NVIDIA's [forum FAQ](https://forums.developer.nvidia.com/t/nvidia-nim-faq/300317) says access is for prototyping, research, development and testing, and counts as production "any non-testing activity including activity serving real end-users".
- **No official rate number.** The FAQ says it differs by model and shows on your account page. Other sites say about 40 requests a minute; not confirmed. Proposed setting: 10 a minute, 100 a day.
- The [public model list](https://integrate.api.nvidia.com/v1/models) had 33 entries. No gpt-oss, Llama chat, Mistral chat or DeepSeek.

| Model | Model licence | Languages on its page |
|---|---|---|
| `qwen/qwen4-35b-a3b` | Apache 2.0 | no list given |
| `nvidia/nemotron-3.5-lightning-30b-a3b` | OpenMDW 1.1 | English, Spanish, French, German, Italian, Japanese |
| `nvidia/nemotron-3.5-bolt-e4b` | OpenMDW 1.1 | the same; meant for customising more than direct use |

No page claims Tamil or Hindi. All three say they support structured output.

### Proposal: question generation first
A weak generator is visible and cannot block anything by itself: cases are checked by rules, and expected values come from confirmed facts.

- Off without `NVIDIA_API_KEY`. Operator only. Not in the default order until the trial below passes.
- Asked for by name, with a permission that names NVIDIA.
- Sent: confirmed facts and public documents. Not sent: chatbot replies, attack messages, secrets.
- Code: a small provider class, since the service takes OpenAI-style requests. The one reference page read (a Llama model) lists no `response_format` or `seed` and refuses other fields, so the schema goes in the prompt and our client checks the JSON, as it does now. To confirm in the trial.

**Trial before use** (at most 20 requests, your approval):
1. valid JSON on the first try in at least 19 of 20;
2. every question in the language asked for, by our language check (English, Tamil, Hindi);
3. you read a sample and find at most 1 in 10 wrong or unnatural;
4. the same facts through Groq, side by side.

### Judging
**Not proposed.** A judge verdict that blocks a release is hard to call trial testing, and the terms rule out production.

If it is wanted later (with a paid subscription, or for report-only verdicts), it needs what the others needed, for that exact model:
- the dev set (60 answers), then the test set (90 answers, 30 of them twice), about 36 requests;
- test kappa of at least 0.6, and your approval, before it goes into `CALIBRATED`;
- faithfulness only; correctness stays report-only;
- again if the model or the prompt changes.

## 9. Tasks and order

Each is one pull request. Tests use made-up repositories and fake replies, with no network and no AI.

| Order | Task | Who | Needs first |
|---|---|---|---|
| 1 | T54: download and read an archive safely, with hostile test archives | Claude Code | decisions 1, 2 |
| 2 | T55: the fixed checks and secret masking | Claude Code | T54 |
| 3 | T56: `POST /apps/{id}/repo-analysis`, operator only, a command line script, API docs | Claude Code | T55 |
| 4 | T57: dashboard page with the link, the findings and what was not read | Antigravity | T56 |
| 5 | T58: take suggestions over into profile, agent pack and connection settings | Claude Code, then Antigravity | T56, T57 |
| 6 | T59: the AI step, with redaction and permission | Claude Code | T58, decision 3 |
| 7 | T60: permission box and AI suggestions on screen | Antigravity | T59 |
| 8 | T61: check on a real public repository of yours | you and Claude Code | T58 |

NVIDIA is separate and can run beside these:

| Order | Task | Who |
|---|---|---|
| N1 | open an account, read and accept the terms, put the key in `.env` | you |
| N2 | provider class and `models.yaml` entry, off by default | Claude Code |
| N3 | the trial above | Claude Code, with your approval |
| N4 | the choice and permission box on screen, if the trial passes | Antigravity |

**Not in the first version:** private repositories, GitLab and others, git history, deep reading of other languages.

## 10. Decisions for you

| # | Question | Recommendation |
|---|---|---|
| 1 | Who can use repository analysis first? | you only. Invited users later, after proof of ownership (a file with a code, committed to the repository) |
| 2 | Store analysis results? | no in the first version: no migration, nothing sensitive kept |
| 3 | May the AI step send system prompts and documents (never code or secrets) to Groq and OpenRouter? | yes, with a box ticked for each analysis |
| 4 | Accept NVIDIA's trial terms? | only if you are content that what is sent may be kept and used for training, and that it is for your own testing |
| 5 | Which NVIDIA model to try? | `qwen/qwen4-35b-a3b`; the Nemotron pages do not list Tamil or Hindi |
| 6 | A GitHub token on the server? | not yet |
