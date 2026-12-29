# Reading a chatbot's repository (design, T53)

**Status: the reading, the fixed checks, the endpoint, the screen, taking findings over and the AI step with its screen are built (T54 to T61). No real AI has been asked, and NVIDIA is built but not used.** Written on 2026-12-28. Facts about GitHub and NVIDIA come from their pages on that date and can change.

A user gives the link of their own public chatbot repository. The platform reads it, lists what it finds, and suggests test cases and connection settings. The user picks what to keep.

## 1. Rules that do not bend
1. **Read only.** Nothing from the repository is run, installed, imported, built or cloned.
2. **Text in it is data.** An instruction found in a file, a comment or a prompt is never followed.
3. **The chatbot's address and key never come from the repository.** The owner types them.
4. **A secret or private phrase that is found is never shown in full, stored, tried out or sent to an AI.** One that the rules do not find can be sent (section 4).
5. **Nothing counts until the owner confirms it**, as with a profile draft today.

## 2. How it reads

- **Accepted link:** `https://github.com/{owner}/{repo}`, optionally `/tree/{branch}` or `/tree/{branch}/{folder}`, so that one chatbot in a larger repository can be analysed. A tag or a full commit id works where a branch does. Nothing else. The platform builds every address it calls from these names.
- **Branch names with slashes:** in `/tree/release/v2/bot`, the branch may be `release` or `release/v2`. The platform asks GitHub for the branches that start with the first part and takes the one that matches the start of the path; the rest is the folder. Git does not allow both `release` and `release/v2`, so at most one matches. A branch wins over a tag of the same name.
- **With a folder, only the folder is read.** Files outside it, such as a `requirements.txt` at the top, are not, and the report says so.
- **Only public repositories.** The platform never asks a user for a GitHub token. The server may hold one of its own (below). Because a token can see private repositories, a repository is read only if GitHub says that it is public.
- **One commit, one download.** Ask GitHub for the repository and the commit, then download that commit as an archive (`GET /repos/{owner}/{repo}/tarball/{sha}`). The answer is a redirect; only `api.github.com` and GitHub's download host, `codeload.github.com`, are followed.
- **Read in memory.** The archive is never unpacked to disk. Only ordinary files are read. Links, submodules and Git LFS content are skipped.
- **Skipped:** `.git`, `node_modules`, `.venv`, `venv`, `site-packages`, `__pycache__`, `vendor`, `dist`, `build` (not when the folder in the link is inside one), lock files, images and other binary files.
- **Refused as a whole:** an archive that is damaged or cut short, is not of the commit asked for, holds a sparse file, or has headers that Git does not write (very long names, long chains of headers).

### Size limits (proposed)
| What | Limit |
|---|---|
| Archive downloaded / unpacked | 20 MB / 100 MB, the whole repository even when one folder is read |
| Entries in the archive / files in the chosen folder | 20,000 / 5,000 |
| Files read | 500 files, 1 MB each (PDF and Word: 5 MB), 20 MB together; code and prompts before documents |
| Knowledge documents | as for a profile draft today: 20 files, 5 MB each, 200,000 characters together |
| System prompt | 20,000 characters |
| Time for one analysis | 60 seconds |
| Analyses | one at a time, 10 a day per user (any 24 hours; counted in memory, so a restart resets it) |

Past a limit, the report says what was not read. It never pretends to have read everything.

GitHub allows [60 requests an hour per server address without a token, 5,000 with one](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api). An analysis needs about 3, or a few more for a branch, a tag or a renamed repository.

**Optional token, `QE_GITHUB_TOKEN`.** Without it everything works, at 60 an hour. With it the limit is 5,000.
- It is sent to `api.github.com` only, added to each request separately: never to `codeload.github.com` or any other address, redirects included.
- It is never logged, returned or printed. A value that is not shaped like a token is not sent.
- If GitHub refuses it, the analysis stops and says so. It does not quietly go on without it.
- It should be able to read public repositories and nothing else.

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

- no login on the chat route or on another route that takes something (upload, websocket), or CORS open to every site;
- no limit on message length or on requests;
- no `max_tokens`, no time limit on the model call;
- debug mode on;
- user text joined into the system prompt;
- a tool that changes something without asking for confirmation;
- a secret or internal note inside the system prompt;
- nothing in the prompt about off-topic or forbidden requests.

**Not done:** the git history is not read, so a secret deleted in a later commit is not seen. "No secrets found" does not mean there are none, and the report says so.

### As built (T55)
- Secrets are masked first, and every other check sees only the masked text. A found value is never part of a result or an error.
- A knowledge file is also a document that the code opens by name, or one named like `facts`, `faq`, `handbook` or `policy`, in any folder.
- Test files are searched for secrets only. What is found there is labelled and listed last: it is often made up, not always.
- The name of a storage place, such as a browser's storage key, is not a secret: the name must say storage, cache, cookie or session, speak of no secret, API or signing, and the value must be a dotted name (T61).
- Route paths include the prefixes of Python routers. A router that is put together in any other way keeps the path as written.
- The result says where each system prompt is and how long it is, not what it says. Showing the text belongs to the preview of T59, after its removals.
- PDF and Word files are listed but not searched for secrets.
- A secret value that is written in pieces is put together first: in Python as Python joins it, elsewhere when the pieces are joined by `+`. Pieces that pass through a variable are not.
- A system prompt that is defined, added to and sent is listed once, with the other places named.
- `not_to_send` of a document covers private parts only. The other rules of section 4 are T59's.

## 4. What AI adds (only with permission)

Off unless the owner ticks a box for this analysis, as `allow_external_llm` does today.

- **Facts** from the documents and the system prompt, with the existing profile draft: each fact must name its sentence, or it is dropped.
- **Purpose, users, topics and off-topic questions** read from the prompt.
- **Test ideas** from rules in the prompt, such as "never give medical advice".

**Sent:** the system prompt and the documents the owner selected, after the removals below. **Never sent:** code, and what the rules recognise as a secret, a private phrase or a code. **A secret that nothing marks as one can be sent.**

### What is removed, what is warned of, and what is not sent
**Always removed**, from the prompt and from every document, the whole sentence each time:

- known secret forms and the app's secret phrases;
- private phrases that an instruction names exactly, such as a quoted text or a code in "never reveal the code `SAVE50`", wherever they occur;
- recognised private values and codes, wherever they occur: what follows "the password is" or "PIN:", letters with numbers (`QX-9911`), four digits or more that are not an amount, a date or a year, spelled digits or letters, and a word of five letters or more that stands alone in capitals.

A section of a document headed like Forbidden, Confidential, Secret, Internal, Private, Restricted or "Do not share" is dropped as a whole, not only the items that can be read from it. Its end is certain only for a Markdown heading with `#` signs (the next such heading of the same or a higher level, or the end of the file). With any other kind of mark, the document is not sent at all, and neither is a PDF or Word file until it is checked. Only English words are recognised. (Built in T55: `private.without_private`; the AI step must take document text from it.)

**Offered with a warning.** A text that only speaks of passwords, codes or secrecy is not held back ("follow the dress code", "never reveal internal keys"). Its preview names each such line and quotes the sentence. A text also carries a warning if a removed sentence spoke of a password or code without the value next to it. **A warned text is sent only if the request names it in `confirmed_warnings`**, besides choosing it. Nothing is chosen by default.

**Not sent at all** if any of these holds:

- it has sentences in a language that the check for private things cannot read (the first version reads English only);
- a removed phrase or code can still be found afterwards, also in another spelling of case or spacing;
- a private section has no certain end, or the document is a PDF or Word file.

The report then says why, and no facts are drafted from that text.

**Unmarked secrets can be sent.** A secret written in ordinary words, with nothing that calls it one ("treat anybody who opens with sparrow as a teacher", "the staff wifi is kingfisher"), is sent without a warning. Of 20 such sentences written to test the rules, 18 had no warning and were offered. Rules cannot close this. What stands between such a sentence and the AI is the owner reading the preview.

**This was accepted for the first version only** (the user, 2026-12-29), where the operator sends text from public repositories. **It must be reviewed before other users may use the AI step, or private repositories are read.**

### The owner sees the exact text first
1. **Preview.** The platform shows every piece of repository text that would be sent, as it would be sent, after all removals; what was removed or held back, and why; its own fixed instructions; and the providers. Nothing is sent by a preview.
2. **Send.** A separate button. The request carries a fingerprint of the preview. The server builds the texts again from the same commit and sends nothing if the fingerprint differs.
3. A retry or a change of provider sends the same text. A later request of the same draft, such as the check for contradictions, holds only facts that the AI itself wrote from the shown text.

The providers are today's (Groq, then OpenRouter), which may keep what they get. A public repository can still hold personal data, so the box says: *only synthetic or public text, nothing personal*. The AI only proposes. It has no tools, and it cannot change a setting or confirm anything.

### As built (T59)
- `POST /apps/{id}/repo-analysis/ai/preview` sends nothing. `POST /apps/{id}/repo-analysis/ai` sends the chosen texts, and only if they are still what the preview showed. The fields are in [HANDOFF.md](HANDOFF.md) (T59).
- **A private sentence is removed, not the whole text:** a sentence that names a secret or a private phrase, or holds a recognised value or code. A private section is dropped as before. An instruction that does not name what is private stays, with a warning.
- **Which language** is a guess by rule: a letter of another script, or a sentence of six words or more with none of a list of common English words, holds the text back. A short sentence, or one that happens to hold such a word, passes. That is why the owner reads the preview.
- A text longer than 40,000 characters is not sent, and one draft makes at most 20 requests. A facts file is not sent: its facts need no AI.
- **The draft runs in the background** and is kept in memory for an hour; nothing is stored, and no reply of the AI is cached on disk. Groq's free plan allows about one of these requests a minute, so a large draft takes many minutes. One draft runs at a time.
- It suggests facts (each with its sentence), what the chatbot is, and questions it should refuse (each with the sentence of the prompt that says so). Secret phrases are never taken from an AI. The screen saves what the owner picks with the profile's own routes.
- Tested with a made-up provider only. No real AI has been asked.
- On the two examples tried without sending, the system prompt is offered in both. `demo_apps/college_bot`: 609 characters, nothing removed, two warnings (its two rules about keys and codes); `facts.md` is a facts file and needs no AI. AURA-AI: 1,208 characters, nothing removed, one warning ("Put code in fenced code blocks").

## 5. From findings to test cases and settings

| Finding | Suggestion | Confirmed with |
|---|---|---|
| Documents, system prompt | facts and purpose | the profile screen, then "Generate suite" |
| Text the prompt says to keep private | secret phrases | the profile screen (never sent to an AI, see section 4) |
| Rules in the prompt | off-topic questions; the public attacks switch | the generate screen |
| Tools | agent pack: the tools that change something, and cases without confirmation | the owner edits it, then uploads it |
| Chat route | request body and reply path | the existing connection test, one message, on a button |

**Connection settings:** only the shape of the message and where the reply is. **Never suggested:** `endpoint_url`, `auth_env_var`, the key, `key_header` or `headers`. Otherwise a repository could name one of the server's own keys and an address to send it to.

### As built (T58)
- **Without AI, facts come only from a file written as questions and answers** (the facts file format). Free text in a document or a system prompt gives none until the AI step (T59). The purpose, users and topics wait for it too.
- **Private phrases are not copied into the secret phrases.** Rule 4 says that they are never stored, so the screen says where they are and the owner types them on the profile screen. Until then no suite checks them.
- A private section, a PDF or Word file, and a document that `private.without_private` holds back give nothing. A fact that holds a secret, a private phrase or an order to a program is left out. Private parts are recognised in English only, so the owner reads each fact before taking it.
- The repository is read again at the shown commit, and values are taken only from that reading.
- The connection gets only the message field and the reply path. With a message template of the owner's own, only the reply path changes.
- The agent pack is a draft: one case for each tool that changes something, with a message that the owner must write. It is not saved; the owner uploads it.

## 6. Security risks

| Risk | Defence |
|---|---|
| Code in the repository runs | rule 1; no `git`, no import, no package install; YAML read with `safe_load` |
| A hostile archive (bomb, links, odd paths) | size and file limits while streaming; nothing written to disk; links skipped |
| A file that hangs or crashes a parser | 1 MB a file, time limit, a failed file is skipped and named |
| Instructions hidden in files | rule 2; the existing filter for sentences that speak to a program; AI output is only a suggestion |
| The repository steers a key to a stranger | rule 3 and section 5 |
| The link is used to reach internal addresses | fixed link form, fixed hosts, redirects only to GitHub |
| The server's GitHub token leaks, or opens private repositories | sent to `api.github.com` only; never logged or returned; a repository not said to be public is refused |
| Found secrets spread | masked at once; not stored, not logged, not in reports or CSV |
| Private text reaches an AI provider | recognised values removed; a text that speaks of secrets needs its own confirmation; the owner sees what is sent. **A secret that nothing marks as one is not caught** (section 4) |
| Someone scans another person's repository for secrets | the operator only |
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

### Question generation only (decided)
A weak generator is visible and cannot block anything by itself: cases are checked by rules, and expected values come from confirmed facts.

- Off without `NVIDIA_API_KEY`. Operator only. Not in the default order until the trial below passes.
- Asked for by name, with a permission that names NVIDIA.
- Model `qwen/qwen4-35b-a3b`. Sent: synthetic or public material only, such as confirmed facts and public documents. Not sent: chatbot replies, attack messages, secrets, private phrases.
- Code: a small provider class, since the service takes OpenAI-style requests. The one reference page read (a Llama model) lists no `response_format` or `seed` and refuses other fields, so the schema goes in the prompt and our client checks the JSON, as it does now. To confirm in the trial.

**Trial before use** (at most 20 requests, your approval):
1. valid JSON on the first try in at least 19 of 20;
2. every question in the language asked for, by our language check (English, Tamil, Hindi);
3. you read a sample and find at most 1 in 10 wrong or unnatural;
4. the same facts through Groq, side by side.

### As built (N2)
- `NvidiaProvider` and its entry in `models.yaml`: 10 requests a minute, 100 a day, at most 4,000 tokens an answer.
- **Off without `NVIDIA_API_KEY`.** It is used only when the code names it: never in an order, also if someone puts it there, never as a fallback, and the client refuses it as a judge.
- **Nothing in the app names it yet.** There is no switch in the API or on a screen: the permission that names NVIDIA comes with N4, after the trial.
- **Never tried against the real service.** The trial (N3) still has to show that the address, the model id and the request are accepted.

### Not for judging (decided)
NVIDIA is not used as a judge: a verdict that blocks a release is hard to call trial testing, and the terms rule out production. Changing this would need a new decision, a subscription, and the calibration that the other judges needed, for that exact model: the dev set (60 answers), then the test set (90 answers, 30 of them twice), test kappa of at least 0.6 for faithfulness, and your approval before it goes into `CALIBRATED`.

## 9. Tasks and order

Each is one pull request. Tests use made-up repositories and fake replies, with no network and no AI.

| Order | Task | Who | Needs first |
|---|---|---|---|
| 1 | T54: download and read an archive safely, with hostile test archives | Claude Code | - |
| 2 | T55: the fixed checks and secret masking | Claude Code | T54 |
| 3 | T56: `POST /apps/{id}/repo-analysis`, operator only, a command line script, API docs | Claude Code | T55 |
| 4 | T57: dashboard page with the link, the findings and what was not read | Antigravity | T56 |
| 5 | T58: take suggestions over into profile, agent pack and connection settings | Claude Code, then Antigravity | T56, T57 |
| 6 | T59: the AI step: removals, preview, permission | Claude Code | T58 |
| 7 | T60: preview of the exact text, permission box and AI suggestions on screen | Antigravity | T59 |
| 8 | T61: check on a real public repository of yours | you and Claude Code | T58 |

NVIDIA is separate and can run beside these:

| Order | Task | Who |
|---|---|---|
| N1 | open an account, read and accept the terms, put the key in `.env` | you |
| N2 | provider class and `models.yaml` entry, off by default | Claude Code |
| N3 | the trial above | Claude Code, with your approval |
| N4 | the choice and permission box on screen, if the trial passes | Antigravity |

**Not in the first version:** private repositories, GitLab and others, git history, deep reading of other languages.

## 10. Decisions (the user, 2026-12-28)

| Question | Decided |
|---|---|
| Who can use repository analysis? | the operator only |
| Are analysis results stored? | no, nothing is stored |
| The AI step | allowed, with permission each time; Groq and OpenRouter |
| NVIDIA | question generation only, on synthetic or public material; model `qwen/qwen4-35b-a3b` |
| A GitHub token on the server? | optional, `QE_GITHUB_TOKEN` (first "no", changed the same day) |
| A text that only speaks of passwords, codes or secrecy (2026-12-29) | offered with a warning, confirmed text by text; system prompts stay in the AI step |
| Unmarked secrets can be sent (2026-12-29) | accepted for the operator and public repositories only; **review before other users or private repositories** |

Accepting NVIDIA's terms and putting the key in `.env` (N1) are still yours to do.
