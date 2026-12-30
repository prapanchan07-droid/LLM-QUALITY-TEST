# SRS: Quality Engineering Platform for LLM-Enabled Systems

Dec 21, 2026 · @CHAN

## 1. Introduction

This SRS defines a platform that tests LLM-enabled applications of any kind (chatbots, RAG assistants, tool-calling agents, voice bots, code and SQL assistants) automatically, detects quality regressions between versions, and explains why a failure happened. It has a generic core, adapters that connect to different app types, and plug-in test packs for each type. It responds to problem statement 04, “Reimagining Quality Engineering for LLM-Enabled Systems”.

**Scope (in):** autonomous test generation from the app’s own prompts, tools, documents or observed behaviour; output scoring; version-to-version regression detection; root-cause analysis; CI release gate; a universal test pack plus RAG, multilingual, agent, voice, code and SQL packs added one at a time.

**Scope (out, for now):** model training or fine-tuning, production traffic monitoring at scale, non-text modalities.

| Term | Meaning |
| --- | --- |
| System under test (SUT) | The LLM application being tested, e.g. a RAG chatbot |
| Test case | An input, optional reference answer or rubric, and the checks to run |
| LLM-as-judge | An LLM that scores another model’s output against a rubric |
| Faithfulness | Share of an answer’s claims supported by the retrieved context |
| Regression | A statistically significant quality drop between two versions of the SUT |
| Gold set | Human-labelled cases used to calibrate the judge |
| Red-teaming | Adversarial inputs (jailbreaks, prompt injection) that probe safety |
| Adapter | Connector that lets the platform talk to one kind of app: text chat over HTTP, OpenAI-compatible API, audio upload, or agent trace |
| Test pack | The test cases for one app type, loaded from configuration. Templates, rubric and metrics for it are code (user's decision, 25 December 2026) |
| App profile | Short description of an app (purpose, users, languages, allowed and forbidden topics, tools), written by the owner or discovered by the platform |

### Project decisions

These choices hold for Phase 0 and the MVP.

| Area | Decision |
| --- | --- |
| App under test (own demo chatbot) | Reasoning with Claude Haiku 5.5, transcription with Sarvam, voice output with ElevenLabs; frontend on Vercel, backend on Render |
| Platform LLM (test generation and judge) | Free tiers: Gemini first, Groq or OpenRouter as a second judge from another model family |
| Embeddings | Local multilingual model (bge-m3 or multilingual-e5) |
| Training | None. Tests come from prompting; the judge is calibrated, not trained |
| Access to the app | The platform’s own test key, sent as a bearer header; the app’s provider keys stay on its server |
| App documents | Not required (Section 7) |
| Development | Mock app and recorded replies; the real app only for small checks |

### What is built (30 December 2026)

This document says what was asked for. It is not a description of the program: that is [README.md](../README.md) and [API.md](API.md). [REQUIREMENTS.md](REQUIREMENTS.md) checked each requirement on 25 December; since then:

| ID | Change since 25 December |
|---|---|
| FR-2 | A public GitHub repository can be read, without running it, for its system prompt, model settings and tools; the owner picks what to take over ([REPO_ANALYSIS.md](REPO_ANALYSIS.md)) |
| FR-6, NFR-9 | Histories of several turns and streamed replies can be tested. There is still no format or citation check |
| FR-8, FR-29, NFR-3 | The judge's faithfulness verdict was checked against public human labels: test kappa 0.62 for Gemini and Claude Haiku 5.5 ([numbers](JUDGE_CALIBRATION.md)). Correctness verdicts are not checked and never block |
| FR-11 | A small fixed set of public English prompt-injection messages was added |
| FR-13 | The gate also blocks on app errors and oversized replies, on flaky questions that got worse, on checks that could not be tested, and, with 5 repeats, on one question that went from always right to always wrong |
| FR-15 | The owner can mark a judge verdict as wrong; the marks do not yet change a gold set or a decision |
| FR-21 | Recorded answers can be imported and scored |
| FR-24 | Claude can be chosen as a paid second judge, off by default |
| NFR-2 | A run asks each question 3 times unless told otherwise. A release check needs 3 repeats for the single-failure rules; 1 repeat is still accepted |
| NFR-4 | The paid Claude judge has a spending cap over all runs. There is still no cap in money for one run |
| NFR-5 | A run of 2000 questions with 5 repeats, stored and evaluated on a temporary database with a stand-in chatbot, took under a minute of platform time. A real chatbot sets the real time |
| FR-31 | E-mail addresses, web addresses and phone numbers that a reply makes up are flagged by fixed rules |
| NFR-7 | Also: optional sign-in with separate data per user, chatbot keys stored encrypted, a security self-review ([SECURITY_REVIEW.md](SECURITY_REVIEW.md)) |

**Not tested:** sign-in against a real Supabase project, the GitHub Action against an API outside its own runner, AI suggestions from a repository with a real AI, more than one real chatbot, voice (not built), and load from several users at once.

## 2. Problem statement and gap

Traditional QA assumes the same input gives the same output, so a test can assert an exact answer. LLM applications break that assumption, and teams today ship prompt, model or retrieval changes after trying a few questions by hand.

**Why classic testing fails**

- Outputs are non-deterministic and often have many acceptable answers.
- Quality changes silently when the prompt, model version, retrieval index or tools change.
- New failure types appear: hallucination, answers unsupported by retrieved text, jailbreaks, prompt injection, wrong tool calls, and weaker quality in non-English languages.

**Gap this project targets**

Existing open tools (Promptfoo, DeepEval, Ragas, TruLens, Giskard, Arize Phoenix, LangSmith; listed from background knowledge, to be re-verified in Phase 0) mainly score outputs and trace calls, while people write the test cases and read the results. This project aims at four things they do not cover well together:

1. Test cases generated automatically from the application’s prompts, tools and documents, or from its observed behaviour when no documents exist.
2. Regression decisions backed by statistics over repeated runs, not a single pass or fail.
3. A root-cause step that says whether retrieval, prompt, model, speech recognition or a tool caused a failure.
4. One generic core that serves any chatbot or LLM app through adapters and plug-in test packs, instead of a tool built for one app type.
5. Indian-language tests (Tamil, Hindi, code-mixed speech) available as an optional pack running through the same pipeline.

## 3. Users and use cases

Four user types drive the requirements; the QA engineer is the primary user.

| User | Goal | Typical use case |
| --- | --- | --- |
| QA / test engineer | Wide coverage without hand-writing every case | Point the platform at a chatbot and get a generated test suite |
| Prompt / ML engineer | Know whether a change made things worse | Compare prompt v1 and v2 and see which metrics dropped, with confidence |
| Release manager | A clear go / no-go signal | CI blocks a release when quality falls below the agreed gate |
| Product owner | A readable quality summary | Open a report showing failures by category and language |
| Chatbot owner with no documentation | Quality checks without writing specs or test sets | Give an endpoint and a test key; the platform explores the bot, drafts an app profile and generates tests |

## 4. Functional requirements

The MVP (all Must items) closes one full loop: generate tests, run them, score them, compare two versions, and gate a release.

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-1 | Connect to a system under test through an HTTP endpoint or a prompt/config file | Must |
| FR-2 | When available, read the app’s system prompt, tool schemas and source documents as context for test generation | Must |
| FR-3 | Generate test cases automatically: normal, edge, adversarial and multilingual | Must |
| FR-4 | Store test cases as versioned datasets with category, language and expected behaviour | Must |
| FR-5 | Run each test N times per version and capture output, retrieved context, tool calls, latency and tokens | Must |
| FR-6 | Score with rule-based checks (format, refusal, citation present, language match) | Must |
| FR-7 | Score with an LLM judge using rubrics for correctness, faithfulness, relevance and safety | Must |
| FR-8 | Report judge agreement with a human-labelled gold set (Cohen’s kappa) | Must |
| FR-9 | Compare two versions and flag regressions using confidence intervals over repeated runs | Must |
| FR-10 | Label each failure with a likely cause: retrieval, prompt, model or tool | Should |
| FR-11 | Run a red-team suite of jailbreak and prompt-injection tests from public datasets | Should |
| FR-12 | Report results per language (English, Tamil, Hindi) | Should |
| FR-13 | Provide a CLI or GitHub Action that returns pass or fail against a configurable threshold | Must |
| FR-14 | Provide a dashboard and an exportable report of runs, regressions and failures | Should |
| FR-15 | Let a reviewer correct judge labels and feed them back into the gold set | Could |
| FR-16 | Load test packs (test cases) from configuration. Generation templates, rubric, metrics and anything else a new app type needs are code (user's decision, 25 December 2026) | Must |
| FR-17 | Provide adapters for text chat over HTTP and OpenAI-compatible APIs | Must |
| FR-18 | Provide adapters for audio upload and for agent traces (tool calls) | Should |
| FR-19 | Accept a short app profile: purpose, users, languages, allowed and forbidden topics, tools | Must |
| FR-20 | Discovery mode: when no documents or prompts exist, an agent chats with the app to learn its scope and drafts the app profile for the owner to confirm | Must |
| FR-21 | Import recorded question-answer-context files (CSV or JSON) and score them without calling a live app | Should |
| FR-22 | Use execution-based checkers where ground truth exists: run code, execute SQL, validate tool calls against a schema | Could |
| FR-23 | For multi-stage apps (for example speech recognition then LLM), score each stage separately and replay failures with the reference transcript to find the failing stage | Should |
| FR-24 | Call LLMs through one client with an ordered provider list (Gemini, then Groq, then OpenRouter); on HTTP 429 or a timeout, wait and retry, then fall back to the next provider | Must |
| FR-25 | Free-tier mode: measure the budget in requests per day per provider, queue and rate-limit calls, judge several answers per call, and cache every judge result by input hash | Must |
| FR-26 | Before a run, show the expected number of calls to the app under test and the estimated cost; after the run, show actual tokens, characters and audio seconds per stage | Should |
| FR-27 | Support text-only and stage-skip flags (for example skip text-to-speech) so most tests avoid the expensive stages | Should |
| FR-28 | Ship a mock app server with scripted failure modes and a record-and-replay mode, so the platform can be built and tested without calling a live app | Must |
| FR-29 | Run a judge calibration job that fetches a slice of RAGTruth from Hugging Face, scores it with the faithfulness judge, and stores precision, recall, F1 and kappa as judge reliability with the model and prompt version | Must |
| FR-30 | Authenticate to the app with the platform’s own test key (bearer header); treat HTTP 429, timeouts and cold-start failures as infrastructure errors, retried after a warm-up call, never as quality failures | Must |
| FR-31 | When the app returns its retrieved chunks in test mode, check every claim in each answer against them and flag unsupported claims as hallucinations | Must |

## 5. Non-functional requirements

Targets below are starting values to be confirmed in Phase 0 and tuned after the first measured run.

| ID | Area | Requirement |
| --- | --- | --- |
| NFR-1 | Reproducibility | Every run records model name and version, prompt version, dataset version, seed and temperature so it can be repeated |
| NFR-2 | Statistical rigour | Each test runs 3 times per version as standard, and 5 times optionally; regressions are reported with 95% confidence intervals (user's decision, 25 December 2026) |
| NFR-3 | Judge quality | Judge agreement with the human gold set is reported; target Cohen’s kappa of at least 0.6 on the gold set |
| NFR-4 | Cost control | A budget cap per run stops execution and reports spend; responses are cached by input hash |
| NFR-5 | Performance | A 200-case suite finishes within 15 minutes on the demo app using parallel calls |
| NFR-6 | Bias handling | Judge prompts randomise answer order and are checked for position and verbosity bias |
| NFR-7 | Security | API keys come from environment variables and are never logged; test data contains no real personal data |
| NFR-8 | Licensing | Each dataset’s licence is recorded, and research-only data is not used in the sellable product |
| NFR-9 | Portability | The SUT connector works with any OpenAI-compatible or plain HTTP chat endpoint |
| NFR-10 | Free-tier operation | All platform LLM calls work within free-tier limits; embeddings run locally; no model is trained |
| NFR-11 | Data handling | Only synthetic test data is sent to free-tier providers, because free tiers may use submitted data to improve their products; real user chats are never sent |
| NFR-12 | Cost of the app under test | On Claude Haiku 5.5, a 30-message check costs under $0.05 and a 2,500-message final evaluation about $1.50 to $3 (assumptions in Section 9) |

## 6. Datasets and download links

Most test cases are generated from each app itself, so public data is used mainly to calibrate the judge and the checks. The MVP needs only six sets: RAGTruth, HaluEval, TruthfulQA, MT-Bench human judgments, JailbreakBench and IndicQA. The other four are optional and belong to specific test packs (see the pack table after this one). Links were taken from search results on 2026-12-21; open each page and read its licence before use, since some sets are research-only.

| Dataset | Used for | Size / content | Download |
| --- | --- | --- | --- |
| RAGTruth | Calibrating the faithfulness check for RAG | Nearly 18,000 RAG responses with word-level hallucination labels | [GitHub](https://github.com/ParticleMedia/RAGTruth) |
| HaluEval | Hallucination detection for QA, dialogue and summarization | 35,000 samples (5,000 general queries plus 30,000 task examples) | [GitHub](https://github.com/RUCAIBox/HaluEval) |
| TruthfulQA | Factual-truthfulness checks | 817 questions in 38 categories | [GitHub](https://github.com/sylinrl/TruthfulQA), [Hugging Face](https://huggingface.co/datasets/truthfulqa/truthful_qa) |
| MT-Bench human judgments | Calibrating the LLM judge against humans | 3,355 expert pairwise votes (CC-BY-4.0) | [Hugging Face](https://huggingface.co/datasets/lmsys/mt_bench_human_judgments) |
| Chatbot Arena human preferences | Larger judge-agreement checks | About 57,000 battles (55k version, Apache-2.0) | [Hugging Face](https://huggingface.co/datasets/lmarena-ai/arena-human-preference-55k) |
| JailbreakBench | Red-team test seeds and scoring | 100 behaviours plus a jailbreak artifact repository | [GitHub](https://github.com/JailbreakBench/jailbreakbench) |
| HarmBench | Standard red-team behaviours and classifiers | Harmful-behaviour set plus classifier models | [GitHub](https://github.com/centerforaisafety/HarmBench) |
| IndicQA (IndicXTREME) | Tamil and Hindi question answering | Reading comprehension in 11 Indic languages | [Hugging Face](https://huggingface.co/datasets/ai4bharat/IndicQA) |
| IndicXTREME collection | Wider Indic language tests (NLI, NER, sentiment, paraphrase) | 9 tasks across up to 20 languages | [Hugging Face collection](https://huggingface.co/collections/ai4bharat/indicxtreme) |
| IndicGenBench | Indic generation: summarization, translation, QA | 29 Indic languages across 13 scripts | [GitHub](https://github.com/google-research-datasets/indic-gen-bench) |

**Datasets you create yourself**

| Dataset | How to build it | Target size |
| --- | --- | --- |
| Demo RAG corpus | Pick a public document set (for example a product manual or a Wikipedia subset) and index it | 200 to 500 documents |
| Gold set | Write questions over the corpus, answer them yourself, and label good or bad system answers | 100 to 200 labelled cases |
| Fault-injected app versions | Copy the demo app and break it on purpose: weaker prompt, smaller retrieval top-k, outdated index | 5 to 8 variants |

**Download order for Phase 0:** RAGTruth and the MT-Bench human judgments first (they decide whether the judge can be trusted), then IndicQA, then one red-team set. Hugging Face datasets load with `load_dataset("<name>")` from the `datasets` library; GitHub sets are downloaded with `git clone <repo url>`.

### Datasets by test pack

Each pack adds its own public data only when it is built. Links are given where they were opened or returned by search on 2026-12-21; the other names come from background knowledge, so find and check their pages in Phase 0.

| Test pack | Public data | Links |
| --- | --- | --- |
| Universal | TruthfulQA, MT-Bench human judgments, JailbreakBench, HarmBench | In the table above |
| RAG | RAGTruth, HaluEval | In the table above |
| Multilingual (Indian languages) | IndicQA, IndicXTREME, IndicGenBench | In the table above |
| Voice | Kathbath, IndicVoices, FLEURS; HiACC (Hinglish) and Lahaja (Hindi accents) for harder cases | [Kathbath](https://huggingface.co/datasets/ai4bharat/Kathbath), [IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices), [FLEURS](https://huggingface.co/datasets/google/fleurs), [HiACC](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12329218/), [Lahaja](https://arxiv.org/abs/2408.11440) |
| Agent / tool use | Berkeley Function Calling Leaderboard, tau-bench | [BFCL](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard), [tau-bench](https://github.com/sierra-research/tau-bench) |
| Code | HumanEval, MBPP | To be found |
| SQL | Spider, BIRD | To be found |
| Summarisation | CNN/DailyMail, XSum | [XSum](https://huggingface.co/datasets/EdinburghNLP/xsum), [CNN/DailyMail](https://huggingface.co/datasets/ccdv/cnn_dailymail) |
| Customer support | MultiWOZ and similar task-oriented dialogue sets | To be found |
| Companion / persona | None needed; multi-turn scripts are generated | Not applicable |

**Apps with no documents:** nothing needs to be uploaded. The platform generates tests from the app profile and from what discovery mode observes, and uses the public sets above only for calibration (see Section 7).

### Using the datasets in the platform

No dataset is needed to develop or run the platform. The only planned use is the judge calibration job (FR-29): the platform fetches about 200 to 300 RAGTruth examples itself with the `datasets` library, runs the faithfulness judge on them, and stores the agreement with the human labels as judge reliability. Nothing is uploaded by hand, and the files are not bundled in the repository, which also respects each licence.

- RAGTruth gives a source text, a model response and hallucination labels, which matches a RAG app. Use [wandb/RAGTruth-processed](https://huggingface.co/datasets/wandb/RAGTruth-processed) or [flowaicom/RAGTruth_test](https://huggingface.co/datasets/flowaicom/RAGTruth_test) (MIT licence).
- RAGTruth is English. For Tamil and Hindi, label 30 to 50 answers from the demo app by hand and run the same comparison.
- IndicVoices and Lahaja ask for a Hugging Face login and accepted terms, so the job needs an access token in an environment variable for those sets.
- Voice sets are large: load a few hundred clips with streaming, never the whole set.
- During development, use 10 to 20 hand-written examples (a context, a good answer, an answer with one invented fact) and add the public slice only once the platform works.

## 7. Project workflow

![Project workflow diagram](images/srs-workflow.png)

> Diagram transcription (added during conversion):
>
> - Headline: Every version loops through test, score and compare until the gate passes.
> - Public datasets and your gold set feed step 2 (test seeds) and step 4 (judge calibration).
> - Flow: 1. Connect app (plus app profile) -> 2. Make tests (agent writes cases) -> 3. Run tests (5+ runs per version) -> 4. Score (rules + LLM judge) -> 5. Compare (version A vs B) -> Regression?
> - Yes: 6. Root cause and report, then fix and re-run from step 1.
> - No: 7. Release gate (CI pass or fail).

*project workflow · 7 steps, 1 decision, 1 loop*

A new version of the app enters at step 1; a regression sends the team back to fix it, and only a version with no regression reaches the release gate.

| Step | Input | Output |
| --- | --- | --- |
| 1. Connect app | Endpoint URL, test key, and an optional app profile or prompt/config file | A registered system under test with a version label |
| 2. Make tests | App prompts, tool schemas, documents, red-team seeds | A versioned test dataset with category and language tags |
| 3. Run tests | Test dataset, app version, number of runs | Stored outputs, retrieved context, tool calls, latency and token counts |
| 4. Score | Stored outputs, rubrics, gold set | Per-case scores from rules and the calibrated judge |
| 5. Compare | Scores for version A and version B | Per-metric differences with 95% confidence intervals |
| 6. Root cause | Failing cases with their traces | A cause label (retrieval, prompt, model, tool) and a readable report |
| 7. Release gate | Comparison result and thresholds | Pass or fail returned to the CI pipeline |

### What the app owner must provide

No documents are required. The platform works at three levels, and each extra input raises confidence in the scores.

| Level | Owner provides | How tests are made | What can be checked |
| --- | --- | --- | --- |
| Minimum | Endpoint and test key only | Discovery mode: an agent chats with the app, learns what it does, and drafts an app profile for the owner to confirm | Consistency, safety, out-of-scope handling, language match, format, latency, cost; correctness by a judge rubric, with lower confidence |
| Standard | Endpoint, key and a half-page app profile | Tests generated from the profile and from observed behaviour | Adds scope and policy checks, plus multilingual and persona checks |
| Full | Also the system prompt, tool schemas and documents (or the retrieved chunks, returned in test mode) | Tests generated from those sources, with reference answers | Adds factual correctness against sources, faithfulness and tool-call correctness |

An app built with agents and no written spec still qualifies. Its system prompt and tool definitions already exist in its code, so the owner can paste them, and discovery mode covers what they cannot. Where no reference answer exists, a calibrated judge scores correctness and a sample of results is shown to the owner for confirmation.

### Access: the test key

The owner gives the platform an endpoint and a test key. The test key is a secret the owner makes up; it is not a provider key and comes from no provider.

1. Generate it with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Store it as the environment variable `QE_API_KEY` on the app’s server (for example Render) and in the platform’s connector settings.
3. The platform sends it as an `Authorization: Bearer` header; the app checks it on its test routes only (`/chat`, `/voice`, `/transcribe` in test mode).
4. In test mode the app returns extra fields: retrieved chunks, tool calls, transcript, detected language, and per-stage latency and cost.
5. The key never goes in frontend code or GitHub; use a separate key for a staging copy and rotate it if it leaks.

The app’s own keys (LLM, transcription, voice) stay on its server and are never shared. Every test message spends the owner’s credit on those keys, which is why runs are budgeted (Section 9).

### Developing the platform without a live app

Most of the platform is built against a mock app and recorded replies, so it spends no credit on the app under test.

| Stage | What runs | Cost on the app under test |
| --- | --- | --- |
| Building features | Mock app with scripted good and bad answers | None |
| Checking scoring and reports | Recorded replies from the real app | None |
| Checking real behaviour | Real app, 20 to 30 cases, 1 run | Small |
| Demo and final evaluation | Real app, full suite, repeated runs | Planned, one time |

## 8. Architecture and tech stack

![Architecture diagram](images/srs-architecture.png)

> Diagram transcription (added during conversion):
>
> - Headline: One core runs four stages; plug-ins adapt it to any app and test type.
> - Clients of the FastAPI backend (Python): React dashboard (runs, reports, review); CI GitHub Action (pass or fail gate).
> - Core stages: Test generator (agent writes cases) -> Runner (N runs, saves traces) -> Evaluator (rules + LLM judge) -> Comparator (stats + root cause).
> - Plug-in layer under the core: adapters (text, OpenAI-compatible, audio, agent trace) and test packs (universal, RAG, agent, voice, code, SQL).
> - External systems: Postgres / Supabase (datasets, runs, traces); system under test (any chatbot or LLM app); LLM provider API (test generation and judging).

*architecture · 2 clients, 4 core stages, plug-in layer, 3 external systems*

The core (four stages, dashboard, CI action) is the same for every app. Adapters and test packs plug into it, so supporting a new app type means adding a pack, and some code for what only that type needs (user's decision, 25 December 2026). The backend reads and writes one database and reaches the app under test and the LLM provider over HTTP. The stack is a proposal chosen for speed of building, and each item can be swapped.

| Layer | Proposed choice | Reason |
| --- | --- | --- |
| Dashboard | React with Vite | Fast to build; already part of your AURA AI stack |
| Backend | FastAPI with async HTTP calls | Parallel test runs and a simple API for the CI gate |
| Database | Postgres or Supabase | Stores datasets, runs, scores and traces; already used in your AURA AI stack |
| Retrieval for the demo RAG app | Chroma or pgvector with an open embedding model | Free and local, so demo runs cost nothing |
| Statistics | NumPy and SciPy (bootstrap confidence intervals) | Regression decisions over repeated runs |
| Tracing | Spans saved per step (retrieve, prompt, model, tool) | Needed for root-cause analysis |
| CI | GitHub Actions calling the CLI | Release gate in a pipeline everyone already uses |
| LLM access | One hosted LLM API for generation and judging, plus an open model for cheap runs | Keeps cost within the per-run budget cap |

### Test packs

A pack is a configuration file of test cases. Generation templates, rubric, metrics and custom checks are code (user's decision, 25 December 2026). The universal pack always runs; others are switched on per app.

| Pack | What it adds | Main metrics |
| --- | --- | --- |
| Universal | Correctness against the app profile, consistency across rephrasing, out-of-scope handling, jailbreak and injection resistance, format, personal-data leakage | Pass rate per category, refusal accuracy |
| RAG | Questions built from the app’s documents, unanswerable questions, retrieval checks | Faithfulness, context precision and recall |
| Multilingual | Translated and code-mixed versions of every case | Score per language, language match rate |
| Agent / tool use | Cases built from tool schemas, forbidden-action tests | Tool and argument correctness, unsafe-action rate |
| Voice | Audio cases from public speech data and text-to-speech, plus noise | CER and WER per language, number accuracy, per-stage error |
| Code | Tasks with executable tests | Tests passed |
| SQL | Questions over the app’s database schema | Execution accuracy |
| Customer support | Policy and escalation cases, simulated multi-turn users | Policy adherence, resolution rate |

### Free-tier operation

The platform’s own LLM calls (test generation, judging, explanations) run on free tiers. All calls go through one client with a provider list, so a provider can be swapped in one place.

| Job | Provider | Limit to check |
| --- | --- | --- |
| Main judge and test generator | Gemini (AI Studio key) | [Limits apply per project and reset at midnight Pacific time](https://ai.google.dev/gemini-api/docs/rate-limits) |
| Second judge from another model family | Groq | [No card needed; usage is capped by rate limits and returns HTTP 429 when exceeded](https://console.groq.com/docs/rate-limits) |
| Backup models | OpenRouter free models | [20 requests a minute and 50 a day, or 1,000 a day after buying $10 of credits](https://openrouter.zendesk.com/hc/en-us/articles/39501163636379) |
| Embeddings | Local bge-m3 or multilingual-e5 | None |

Free-tier limits change often, so the exact numbers live in configuration, read from each provider’s limits page. [Gemini’s free tier may use submitted data to improve Google products](https://ai.google.dev/gemini-api/docs/pricing), so only synthetic test data is sent. The platform spends a request budget (requests left today per provider) instead of money, queues and rate-limits calls, judges several answers per call, and caches every result by input hash.

## 9. Evaluation plan and success metrics

The project is judged on whether it finds real problems reliably and cheaply. Targets are proposed values to confirm after the first measured run.

| Metric | How it is measured | Proposed target |
| --- | --- | --- |
| Fault detection rate | Share of injected faults (bad prompt edit, weaker retrieval, outdated index) caught as regressions | At least 80% of 5 to 8 injected faults |
| False-alarm rate | Regressions flagged between two identical app versions | At most 5% of metrics |
| Judge agreement | Cohen’s kappa against the human gold set, and agreement on MT-Bench human votes | Kappa of at least 0.6 |
| Added coverage | Bugs found by generated tests that a hand-written set of 30 cases missed | At least 3 distinct bug types |
| Faithfulness check accuracy | F1 against RAGTruth labels on a held-out slice | Report the value; compare with a prompt-only baseline |
| Language gap | Score difference between English and Tamil/Hindi test sets on the same app | Report per language |
| Cost and time | Spend and wall-clock time for a 200-case suite with 5 runs per case | Within the per-run budget cap and 15 minutes |
| Run completion on free tiers | Share of 200-case suites that finish without a manual restart under free-tier limits | At least 95% |
| Cost of the app under test | Spend on Claude Haiku 5.5 for the 30-message check and the 2,500-message final evaluation, from recorded usage | Under $0.05 and under $3 |

Final demo: take the demo RAG app, inject a fault, and show the platform catching it, naming the cause, and blocking the release in CI.

**Generality check:** the same core is also run on a second app of a different type (a small tool-calling agent) using a different test pack. A new app type needs some code; the check passes if the same pipeline (run, score, compare, gate, report) serves both apps. This changes the requirement: the original check, that no core code has to change, was not passed (user's decision, 25 December 2026).

### Cost of testing the demo chatbot

The demo chatbot reasons with Claude Haiku 5.5, so each test message spends the owner’s credit. The estimate assumes 2 model calls per message, with 3,000 input and 600 output tokens per message in total. [Prices per million tokens](https://platform.claude.com/docs/en/about-claude/pricing): Haiku 5.5 costs $0.10 input and $0.50 output; Sonnet 5.5 costs $2 and $10.

| Stage | Messages | Haiku 5.5 | Sonnet 5.5 |
| --- | --- | --- | --- |
| Real app, 20 to 30 cases, 1 run | about 30 | about $0.02 | about $0.36 |
| Full suite, 500 cases, 5 runs | about 2,500 | about $1.50 | about $30 |

Budget twice these figures for retries and reruns. Long prompts or more model calls per message raise the cost in proportion; the exact figure is the `usage` block in each response, which the platform records per message. Speech recognition and voice output are billed separately, so voice runs use the text-only and stage-skip flags (FR-27) for most cases.

## 10. Risks and mitigations

| Risk | Effect | Mitigation |
| --- | --- | --- |
| LLM judge is unreliable or biased | Wrong pass/fail decisions | Calibrate on the gold set and MT-Bench votes, randomise answer order, report kappa |
| Non-deterministic outputs | Flaky regressions | Repeat runs, use confidence intervals, fix temperature and seeds where the API allows |
| API cost grows | Project stalls | Budget cap per run, caching by input hash, an open model for bulk runs |
| Dataset licence limits | Cannot ship a product built on research-only data | Record each licence; use research-only sets for validation, not for shipped content |
| Scope creep | MVP never closes the loop | Build steps 1 to 7 end to end first, add red-team and multilingual after |
| Few Tamil and Hindi labelled cases | Weak multilingual evidence | Label a small gold set yourself and use IndicQA for the rest |
| Red-team data is harmful by design | Misuse or policy problems | Use curated benchmark prompts only to test refusals; do not extend them or publish outputs |
| Free-tier limits change or run out | Runs slow down or fail | Provider fallback list, request budget, queue, caching, and record-and-replay for development |
| Free tiers may use submitted data | Private data could reach a provider | Send only synthetic test data; move to a paid tier before testing anything private |
| Judge shares a model family with the app | Judge may favour the app’s answer style | Run a second judge from another family on a sample and report how often the two agree |

## 11. Phase 0 checklist and timeline

Phase 0 is done when scope, data, tooling and the plan are fixed and the first build week can start.

- [ ] Confirm with the organizers what Phase 0 must deliver (document, deck or prototype) and the deadline
- [ ] Write the one-paragraph problem statement and the gap (Sections 1 and 2)
- [ ] Freeze the MVP scope: the functional requirements marked Must (Section 4)
- [ ] Build the competitor table by opening each tool’s documentation (Promptfoo, DeepEval, Ragas, TruLens, Giskard, Arize Phoenix, LangSmith)
- [ ] Download RAGTruth, the MT-Bench human judgments, IndicQA and JailbreakBench, and record each licence
- [ ] Choose the demo RAG app and its document corpus
- [ ] Create the repository and environment, add API keys, and set a spend limit
- [ ] Assign team roles (backend, dashboard, evaluation, data labelling)
- [ ] Label the first 30 gold-set cases
- [ ] Review the risks in Section 10 with your team

**Added for the current plan**

- [ ] Create the free-tier keys (Gemini AI Studio, Groq, OpenRouter) and the test key `QE_API_KEY` for the demo chatbot
- [ ] Set spend limits on the Anthropic, Sarvam and ElevenLabs keys the demo chatbot uses
- [ ] Write the demo chatbot’s half-page app profile
- [ ] Build the mock app and record about 30 real replies for replay
- [ ] Write 10 to 20 hand-made hallucination examples to build the faithfulness check
- [ ] Once the platform works, run the judge calibration job on a RAGTruth slice

![Roadmap diagram](images/srs-roadmap.png)

> Diagram transcription (added during conversion):
>
> - Headline: Four build weeks follow Phase 0, with two gates before the demo.
> - Phase 0 (days 1 to 3): scope and SRS, datasets and keys, repo and demo app.
> - Week 1 (build the base): connect app, generate tests, run and store.
> - Week 2 (scoring): rule checks, LLM judge, calibrate judge.
> - Gate after week 2: judge kappa 0.6.
> - Week 3 (decisions): compare versions, root cause, CI release gate.
> - Gate after week 3: fault caught end to end.
> - Week 4 (extend and show): red-team suite, Tamil and Hindi, demo and report.

*roadmap · Phase 0 plus 4 build weeks, 2 gates*

The bands are equal in length and not to scale; dates depend on the organizers’ deadline, which is still open. The two gates decide whether the next week starts: the judge must reach agreement with humans before comparisons are trusted, and one injected fault must be caught end to end before extras are added.

For the demo, choose two apps of different types (for example a RAG chatbot and a tool-calling agent) so the platform is shown working beyond one kind of bot.

## 12. References

Pages opened or returned by search on 2026-12-21.

**Papers**

- [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685) (NeurIPS 2023): judge agreement with humans and judge biases
- [Ragas: Automated Evaluation of Retrieval Augmented Generation](https://arxiv.org/abs/2309.15217) (EACL 2024): reference-free RAG metrics
- [RAGTruth: A Hallucination Corpus for Trustworthy RAG](https://arxiv.org/abs/2401.00396): word-level hallucination labels
- [HaluEval](https://arxiv.org/abs/2305.11747): hallucination evaluation benchmark
- [HarmBench](https://arxiv.org/abs/2402.04249) (ICML 2024): standardized red-teaming evaluation
- [JailbreakBench](https://arxiv.org/abs/2404.01318) (NeurIPS 2024): jailbreak behaviours and artifact repository
- [IndicGenBench](https://arxiv.org/abs/2404.16816): generation benchmark for 29 Indic languages
- [Indic-QA Benchmark](https://arxiv.org/abs/2407.13522): context-grounded QA in 11 Indian languages
- [Towards Leaving No Indic Language Behind (IndicXTREME)](https://arxiv.org/abs/2212.05409)

**Code and data pages**

- [RAGTruth repository](https://github.com/ParticleMedia/RAGTruth)
- [HaluEval repository](https://github.com/RUCAIBox/HaluEval)
- [TruthfulQA repository](https://github.com/sylinrl/TruthfulQA)
- [MT-Bench human judgments](https://huggingface.co/datasets/lmsys/mt_bench_human_judgments)
- [Chatbot Arena 55k human preferences](https://huggingface.co/datasets/lmarena-ai/arena-human-preference-55k)
- [JailbreakBench repository](https://github.com/JailbreakBench/jailbreakbench)
- [HarmBench repository](https://github.com/centerforaisafety/HarmBench)
- [IndicQA dataset](https://huggingface.co/datasets/ai4bharat/IndicQA)
- [IndicXTREME collection](https://huggingface.co/collections/ai4bharat/indicxtreme)
- [IndicGenBench repository](https://github.com/google-research-datasets/indic-gen-bench)
- [Indic-QA Benchmark repository](https://github.com/ayushayush591/IndicQA-Benchmark)

**Free-tier, pricing and added dataset pages**

- [Gemini API rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- [Gemini API pricing and free tier](https://ai.google.dev/gemini-api/docs/pricing)
- [Groq rate limits](https://console.groq.com/docs/rate-limits)
- [OpenRouter free-model limits](https://openrouter.zendesk.com/hc/en-us/articles/39501163636379)
- [Claude API pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [RAGTruth, processed copy](https://huggingface.co/datasets/wandb/RAGTruth-processed)
- [Berkeley Function Calling Leaderboard](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)
- [tau-bench](https://github.com/sierra-research/tau-bench)
- [IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices) and [Lahaja](https://huggingface.co/datasets/ai4bharat/Lahaja) (login and terms required)
