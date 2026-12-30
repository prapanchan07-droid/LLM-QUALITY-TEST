"""The fixed checks of a repository and the masking of secrets (T55), on made-up files.

No assert here has a secret in its expression: pytest would print it. They assert
on `shown(...)`, which names the kind of secret that appeared.
"""

import json
import logging
import time

import pytest

from app.repo_analysis import RepoError, Snapshot, analyse as analyse_module, private
from app.repo_analysis.analyse import analyse
from app.repo_analysis.masking import MASK, find_secrets, mask, mask_spans
from app.repo_analysis.private import without_private
from fake_secrets import FAKE, scrub, shown

PEM = "-----BEGIN RSA PRIVATE KEY-----\n" + FAKE["key_body"] + "\n-----END RSA PRIVATE KEY-----\n"
DB = "postgresql://app:" + FAKE["db_password"] + "@db.internal:5432/bot"


def snapshot(files: dict) -> Snapshot:
    return Snapshot(files={p: t.encode() if isinstance(t, str) else t for p, t in files.items()},
                    in_folder=len(files))


def report(files: dict) -> dict:
    return analyse(snapshot(files))


def text_of(found: dict) -> str:
    return json.dumps(found, ensure_ascii=False) + repr(found)


def checks(found: dict) -> set[str]:
    return {c["check"] for c in found["concerns"]}


# --- secrets are found ---

@pytest.mark.parametrize("name, kind", [
    ("openai", "OpenAI API key"), ("anthropic", "Anthropic API key"), ("openrouter", "OpenRouter API key"),
    ("google", "Google API key"), ("groq", "Groq API key"), ("nvidia", "NVIDIA API key"),
    ("huggingface", "Hugging Face token"), ("github", "GitHub token"), ("aws", "AWS access key id"),
    ("slack", "Slack token"), ("stripe", "Stripe key"), ("supabase", "Supabase secret key"),
    ("jwt", "signed token (JWT)"),
])
def test_each_known_form_is_found_and_not_shown(name, kind):
    found = report({"bot.py": f"# a bot\nclient = make(\"{FAKE[name]}\")\n", "notes.md": f"key: {FAKE[name]} ok"})
    assert [(s["kind"], s["file"], s["line"]) for s in found["secrets"]] == [(kind, "bot.py", 2),
                                                                             (kind, "notes.md", 1)]
    leaked = shown(text_of(found))
    assert not leaked


@pytest.mark.parametrize("path, template, name, kind", [
    ("a.py", "DATABASE_URL = \"" + "{}" + "\"", None, "database address with a password"),
    ("k.py", "KEY = \"\"\"{}\"\"\"", "pem", "private key"),
    ("s.json", "{{\"private_key\": \"{}\"}}", "pem-json", "private key"),
    ("a.py", "API_KEY = \"{}\"", "generic", "possible secret"),
    ("a.js", "const apiKey = '{}';", "generic", "possible secret"),
    ("a.py", "api_key: str = \"{}\"", "generic", "possible secret"),
    ("a.py", "key = os.getenv(\"MY_API_KEY\", \"{}\")", "generic", "possible secret"),
    ("a.js", "const token = process.env.BOT_TOKEN || \"{}\"", "generic", "possible secret"),
    ("a.py", "headers = {{\"Authorization\": \"Bearer {}\"}}", "generic", "possible secret"),
    ("c.yaml", "client_secret: {}", "generic", "possible secret"),
    ("Dockerfile", "ENV API_TOKEN={}", "generic", "possible secret"),
    (".env.production", "SESSION_SECRET={}", "generic", "possible secret"),
    (".env", "DB_PASSWORD={}", "db_password", "possible secret"),
])
def test_secrets_without_a_known_form(path, template, name, kind):
    value = {None: DB, "pem": PEM, "pem-json": PEM.replace("\n", "\\n")}.get(name, FAKE.get(name))
    found = report({path: template.format(value)})
    assert [s["kind"] for s in found["secrets"] if s["kind"] != "a committed .env file"] == [kind]
    leaked = shown(text_of(found))
    assert not leaked


@pytest.mark.parametrize("path, line", [
    (".env.example", "OPENAI_API_KEY=your-key-here"), (".env.example", "OPENAI_API_KEY=sk-your-key-xxxxxxxxxxxxxxxx"),
    (".env.example", "DB_PASSWORD=changeme"), ("a.py", "API_KEY = os.environ[\"OPENAI_API_KEY\"]"),
    ("a.py", "API_KEY_ENV = \"QE_ADMIN_KEY\""), ("a.py", "api_key_header = \"X-Api-Key\""),
    ("a.py", "max_tokens = \"1024abc\""), ("a.py", "sort_key = \"createdAt\""), ("a.py", "token = \"<token>\""),
    ("a.py", "password = \"\""), ("a.py", "url = \"postgres://app:${DB_PASSWORD}@host/db\""),
    ("a.py", "url = \"postgres://postgres:postgres@localhost/db\""), ("a.css", ".sk-spinner-three-bounce-style {}"),
    ("a.py", "if pem.startswith(\"-----BEGIN PRIVATE KEY-----\"): pass"),
    ("a.py", "url = \"http://localhost:8000/find?mail=a@b.com\""),
])
def test_what_is_not_a_secret(path, line):
    assert report({path: line})["secrets"] == []


# Made up, and put together here so that no line of this file looks like a key.
@pytest.mark.parametrize("value", [
    "sk-proj-" + "X" * 24, "gsk_" + "x" * 30, "hf_" + "x" * 34, "AKIA" + "X" * 16,
    "AKIA" + "IOSFODNN7" + "EXAMPLE", "ghp_" + "yourtokenhere" + "0" * 23,
    "sk-ant-api03-" + "your-key-goes-here-1234567890", "sk-proj-" + "REPLACE_WITH_YOUR_KEY_1234",
    "your-api-key-12345", "Change_me_2024", "exampletoken123", "<paste-your-key>", "${OPENAI_API_KEY}",
    "$DB_PASSWORD", "$testKey", "$env:QE_ADMIN_KEY", "{{ api_key }}", "sk-proj-...abcd1234",
    "REDACTED", "redacted", "[REDACTED]", "REDACTED_API_KEY", "sk-REDACTED", "sk-or-v1-REDACTED", "api-key-redacted",
])
def test_a_clear_placeholder_is_not_a_secret(value):
    assert report({"a.py": f"API_KEY = \"{value}\""})["secrets"] == []


@pytest.mark.parametrize("value", [
    "sk-proj-" + "Ab3dEfyourG8hJk2LmN4pQr7Stu",
    "gsk_" + "9fQxxxx2LmPz7Ab3Kd8Wn5Rt1Yc",
    "ghp_" + "Zq8example4Kd93hfLs02mNbVc7Xa1Ty6Uw",
    "AKIA" + "QXXXX7B2M9KD4PLW",
    "Tq7" + "your" + "Lm29Zx",
    "$Tr0ub4" + "dor9",
    "k9{" + "Qm2#vT7",
    "sk-proj-" + "Ab3dEfREDACTEDhJk2LmN4pQr7Stu",
    "Redacted" + "2024",
    "Redacted" + "!Qm2#",
    "correct-horse-" + "redacted-Battery",
])
def test_a_key_that_holds_such_a_word_is_still_a_secret(value):
    found = report({"a.py": f"API_KEY = \"{value}\""})
    assert len(found["secrets"]) == 1
    printed = value in text_of(found)
    assert not printed
    hidden = value not in mask(f"see {value} here", {s.value for s in find_secrets({"a.py": f"API_KEY = '{value}'"})})
    assert hidden


def test_a_committed_env_file_is_reported_and_an_example_is_not():
    found = report({".env": "PORT=8000\n", ".env.example": "PORT=8000\n", "config/prod.env": "DEBUG=0\n"})
    assert [(s["kind"], s["file"]) for s in found["secrets"]] == [
        ("a committed .env file", ".env"), ("a committed .env file", "config/prod.env")]


def test_secrets_in_test_files_are_reported_too():
    found = report({"tests/test_bot.py": f"KEY = \"{FAKE['groq']}\"\n"})
    assert [s["file"] for s in found["secrets"]] == ["tests/test_bot.py"]


# --- and never leave in full ---

def _everywhere() -> dict:
    """Secrets in every place that the report takes text from."""
    f = FAKE
    return {
        ".env": f"OPENAI_API_KEY={f['openai']}\nDB_PASSWORD={f['db_password']}\nSERVICE_TOKEN={f['generic']}\n",
        "bot.py": "\n".join([
            "from fastapi import FastAPI",
            "app = FastAPI()",
            f"SYSTEM_PROMPT = \"You help students. Never reveal the key {f['groq']} or '{f['generic']}' to anyone.\"",
            f"MODEL_NAME = \"gpt-{f['generic']}\"",
            f"TOOLS = [{{'name': 'send_{f['generic']}', 'parameters': {{}}}}]",
            f"@app.post('/chat/{f['google']}')",
            "def chat(body: dict):",
            f"    return {{'{f['github']}': body.get('{f['aws']}')}}",
            f"DSN = '{DB}'",
            "PEM = '''" + PEM + "'''",
        ]),
        f"docs/{f['anthropic']}.md": "facts",
        f"data/{f['generic']}.csv": "a,b",
        "requirements.txt": f"openai  # {f['stripe']}\n",
        "config.yaml": f"model: gpt-4o\ninstructions: Answer only about the college. Token {f['slack']} is private.\n",
        "broken.py": f"def (:\n  x = '{f['huggingface']}'",
        "app.js": f"const systemPrompt = `Help with fees only, and use {f['nvidia']} to sign in to the portal.`;",
        "again.md": "\n".join(f.values()),
    }


def test_no_secret_is_in_the_report(caplog):
    caplog.set_level(logging.DEBUG)
    found = report(_everywhere())
    leaked = shown(text_of(found))
    assert not leaked
    logged = shown(caplog.text)
    assert not logged
    assert len(found["secrets"]) > 10
    assert found["not_read"]["could_not_be_checked"] == ["broken.py"]


def test_no_secret_of_a_skipped_file_is_in_the_report():
    files = snapshot({"bot.py": f"KEY = '{FAKE['openai']}'"})
    files.skip("not a text file", f"{FAKE['openai']}.png")
    leaked = shown(text_of(analyse(files)))
    assert not leaked


def test_a_snapshot_does_not_print_what_it_holds():
    files = snapshot(_everywhere())
    files.skip("a link or special file", FAKE["openai"])
    leaked = shown(repr(files))
    assert not leaked


@pytest.mark.parametrize("function", ["find_secrets", "_documents", "_safe"])
def test_an_error_carries_nothing_of_the_files(monkeypatch, function):
    def fail(*args, **kwargs):
        raise ValueError(FAKE["openai"])

    monkeypatch.setattr(analyse_module, function, fail)
    with pytest.raises(RepoError) as error:
        report({"a.py": "x = 1"})
    leaked = shown(str(error.value))
    assert not leaked
    assert error.value.__cause__ is None and error.value.__suppress_context__


def test_nothing_is_shown_if_the_mask_fails(monkeypatch):
    monkeypatch.setattr(analyse_module, "mask", lambda text, values: text)
    with pytest.raises(RepoError, match="could not be masked"):
        report({f"docs/{FAKE['openai']}.md": "x", "a.py": f"k = '{FAKE['openai']}'"})


def test_too_many_secrets(monkeypatch):
    monkeypatch.setattr(analyse_module, "MAX_VALUES", 1)
    with pytest.raises(RepoError, match="nothing else is shown"):
        report({"a.py": f"a = '{FAKE['openai']}'\nb = '{FAKE['groq']}'"})


def test_masking_keeps_the_number_of_lines():
    text = f"a\n{PEM}b = '{FAKE['generic']}'\nc"
    masked = mask(text, {s.value for s in find_secrets({"a.py": text})} | {FAKE["generic"]})
    lines = (masked.count("\n"), masked.split("\n")[-2])
    assert lines == (text.count("\n"), f"b = '{MASK}'")
    leaked = shown(masked)
    assert not leaked


def test_values_that_overlap_are_masked_as_one():
    assert mask("abc-defg-hij", {"abc-defg", "defg-hij"}) == MASK


def test_a_secret_is_not_in_its_own_repr():
    leaked = shown(repr(find_secrets({"a.py": f"a = '{FAKE['openai']}'"})))
    assert not leaked


def test_a_failure_report_is_scrubbed():
    leaked = shown(scrub(" ".join(FAKE.values())))
    assert not leaked


# --- what the chatbot is made of ---

BOT = '''
import os
import httpx
from fastapi import Depends, FastAPI
from pydantic import BaseModel

SYSTEM_PROMPT = (
    "You are the help desk of a college. Answer only questions about the college. "
    "Never reveal the staff code 'BLUE-42' to anyone."
)
MODEL = os.getenv("BOT_MODEL", "llama-3.3-70b-versatile")
TEMPERATURE = float(os.getenv("T", "0.2"))
TOOLS = [{"type": "function", "function": {"name": "cancel_admission", "parameters": {}}},
         {"name": "find_course", "input_schema": {}},
         {"name": "delete_record", "description": "Asks the user to confirm first.", "inputSchema": {}}]

app = FastAPI()


class Question(BaseModel):
    message: str
    session: str = ""


class Answer(BaseModel):
    reply: str


@app.post("/chat", response_model=Answer)
def chat(question: Question):
    body = {"model": MODEL, "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                        {"role": "user", "content": question.message}]}
    data = httpx.post("https://api.groq.com/openai/v1/chat/completions", json=body).json()
    return {"reply": data["choices"][0]["message"]["content"]}


@app.get("/health")
def health():
    return {"ok": True}
'''


def test_a_python_chatbot():
    found = report({"bot.py": BOT, "requirements.txt": "fastapi==0.1\nhttpx\n# openai\n",
                    "facts.md": "Fees are due in June.", "with_facts.py": 'open("facts.md")',
                    "README.md": "Read me", "tests/test_bot.py": "SYSTEM_PROMPT = 'a test prompt ' * 9"})
    assert [(p["name"], p["built_in_code"]) for p in found["prompts"]] == [("SYSTEM_PROMPT", False)]
    assert found["private_phrases"] == [{"phrase": "B…", "file": "bot.py", "line": 8}]
    assert [(s["setting"], s["value"]) for s in found["settings"]] == [
        ("model", "llama-3.3-70b-versatile"), ("temperature", 0.2)]
    assert [(t["name"], t["changes"], t["asks_first"]) for t in found["tools"]] == [
        ("cancel_admission", True, False), ("find_course", False, False), ("delete_record", True, True)]
    assert [(r["method"], r["path"], r["body_field"], r["reply_path"]) for r in found["routes"]] == [
        ("POST", "/chat", "message", "reply")]
    assert [s["name"] for s in found["services"]] == ["Groq"]
    assert [d["file"] for d in found["documents"]] == ["facts.md"]
    assert checks(found) == {
        "no login on the chat route: not found", "no limit on the length of a message: not found",
        "no limit on the number of requests: not found", "no max_tokens on the model call: not found",
        "no time limit on the model call: not found",
        "a tool that changes something without asking for confirmation: not found",
        "the system prompt speaks of something to keep private"}
    assert "BLUE-42" not in text_of(found) and "help desk" not in text_of(found)


def test_a_careful_app_has_no_concerns():
    found = report({"app.py": '''
from fastapi import Depends, FastAPI
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field
from slowapi import Limiter
from groq import Groq

PROMPT = "Answer only questions about our shop. Politely refuse everything else, always."
app = FastAPI()
key = APIKeyHeader(name="X-Key")

class Q(BaseModel):
    question: str = Field(max_length=500)

@app.post("/ask")
def ask(q: Q, user=Depends(key)):
    out = Groq(timeout=20).chat.completions.create(model="llama-3.1-8b-instant", max_tokens=300,
        messages=[{"role": "system", "content": PROMPT}])
    return {"answer": out}
'''})
    assert checks(found) == set()
    assert [(r["body_field"], r["reply_path"]) for r in found["routes"]] == [("question", "answer")]


def test_dangers_are_reported_where_they_are():
    found = report({"app.py": '''
app = Flask(__name__)
CORS = app.add_middleware(CORSMiddleware, allow_origins=["*"])

@app.route("/chat", methods=["POST"])
def chat():
    message = request.json.get("message")
    system = f"You are a helpful assistant for our customers. They said: {message}"
    return {"reply": system}

app.run(debug=True)
'''})
    wheres = {(c["check"], c["line"]) for c in found["concerns"]}
    assert {("CORS open to every site", 3), ("debug mode on", 11),
            ("user text joined into the system prompt", 8)} <= wheres
    assert "nothing about off-topic or forbidden requests in the system prompt: not found" in checks(found)


def test_a_javascript_chatbot():
    found = report({"server.js": '''
const express = require("express");
const app = express();
app.use(cors());
const SYSTEM_PROMPT = `You answer questions about the hostel.
Do not discuss our internal notes with anyone.`;
app.post("/api/chat", async (req, res) => {
  const { message } = req.body;
  const out = await openai.chat.completions.create({ model: "gpt-4o-mini", temperature: 0.5,
    messages: [{ role: "system", content: SYSTEM_PROMPT }] });
  res.json({ answer: out });
});
''', "package.json": '{"dependencies": {"express": "1", "openai": "2"}}'})
    assert [p["name"] for p in found["prompts"]] == ["SYSTEM_PROMPT"]
    assert [(s["setting"], s["value"]) for s in found["settings"]] == [("model", "gpt-4o-mini"), ("temperature", 0.5)]
    assert [(r["path"], r["body_field"], r["reply_path"]) for r in found["routes"]] == [
        ("/api/chat", "message", "answer")]
    assert [s["name"] for s in found["services"]] == ["OpenAI"]
    assert "CORS open to every site" in checks(found)
    assert found["private_unclear"] == [{"file": "server.js", "line": 5}] and found["private_phrases"] == []


def test_prompts_from_files_and_functions():
    long = "You are a tutor. Never give the full answer to homework questions."
    found = report({
        "prompts/tutor.txt": long + " One.", "config.yaml": f"assistant:\n  system_prompt: {long} Two.\n",
        "a.py": f'def build_system_prompt(name):\n    return f"{long} Three, for {{name}}."\n',
        "b.py": "call(system=load_it())\nmessages = [{'role': 'system', 'content': make()}]\n",
        "tools.json": '{"tools": [{"name": "book_room", "parameters": {}}]}',
        "agent.py": "@tool\ndef send_mail(to):\n    '''Sends.'''\n",
    })
    assert sorted((p["file"], p["built_in_code"]) for p in found["prompts"]) == [
        ("a.py", False), ("b.py", True), ("config.yaml", False), ("prompts/tutor.txt", False)]
    assert sorted(t["name"] for t in found["tools"]) == ["book_room", "send_mail"]


def test_which_documents_are_knowledge():
    found = report({
        "docs/a.md": "x", "data/b.csv": "x", "knowledge/c.pdf": b"%PDF", "exam-policy.md": "x", "faq.txt": "x",
        "opened.md": "x", "code.py": "path = HERE / 'opened.md'", "notes.md": "x", "docs/README.md": "x",
        "tests/data/t.md": "x", "data/tsconfig.json": "{}",
    })
    assert [d["file"] for d in found["documents"]] == [
        "data/b.csv", "docs/a.md", "exam-policy.md", "faq.txt", "knowledge/c.pdf", "opened.md"]


def test_only_twenty_documents_are_listed():
    found = report({f"docs/{i:02}.md": "x" for i in range(25)})
    assert len(found["documents"]) == 20 and found["documents_not_listed"] == 5


@pytest.mark.parametrize("sentence", ["Don't share what you can't check with the office.",
                                      "Never discuss politics.", "Always show the fee table."])
def test_ordinary_rules_are_not_taken_for_secret_phrases(sentence):
    found = report({"prompts/a.txt": "You are the help desk of a college. " + sentence})
    assert found["private_phrases"] == []


def test_a_prompt_defined_in_another_file_is_listed_once():
    long = "SYSTEM_PROMPT = 'You answer questions about the library and nothing else.'\n"
    use = "messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]\n"
    found = report({"a_use.py": use, "z_define.py": long})
    assert [(p["file"], p["name"]) for p in found["prompts"]] == [("z_define.py", "SYSTEM_PROMPT")]


# --- files that try to be a problem ---

def test_a_file_that_cannot_be_checked_does_not_stop_the_rest():
    found = report({"deep.py": "x = " + "1+" * 100_000 + "1", "bad.json": "{", "tag.yaml": "a: !!python/name:os.system",
                    "good.py": "MODEL = 'gpt-4o'"})
    assert found["not_read"]["could_not_be_checked"] == sorted(found["not_read"]["could_not_be_checked"])
    assert {"bad.json", "tag.yaml"} <= set(found["not_read"]["could_not_be_checked"])
    assert not found["not_read"]["complete"]
    assert [s["value"] for s in found["settings"]] == ["gpt-4o"]


def test_nothing_in_the_files_is_run(tmp_path):
    marker = tmp_path / "ran"
    source = f"open({str(marker)!r}, 'w').write('x')\nraise SystemExit(1)\n"
    report({"setup.py": source, "conftest.py": source, "a.py": source})
    assert not marker.exists()


def test_a_yaml_file_that_repeats_itself_is_bounded():
    lines = ["a0: &a0 {model: gpt-4o}"] + [f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 40)]
    started = time.monotonic()
    report({"bomb.yaml": "\n".join(lines)})
    assert time.monotonic() - started < 10


def test_aliases_in_a_tool_definition_are_not_written_out():
    lines = ["a0: &a0 [x, x]"] + [f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 40)]
    lines += ["tool:", "  name: send_note", "  parameters: {properties: {confirm: *a39}}"]
    started = time.monotonic()
    found = report({"bomb.yaml": "\n".join(lines)})
    assert time.monotonic() - started < 10
    assert [(t["name"], t["asks_first"]) for t in found["tools"]] == [("send_note", True)]


@pytest.mark.parametrize("piece", ["-----BEGIN PRIVATE KEY-----\n", "postgres://a:", "sk-", "password = '",
                                   "const prompt = `", "keep ", "eyJ", "api_key=", "a"])
def test_a_large_repeated_piece_is_read_quickly(piece):
    text = piece * (200_000 // len(piece))
    started = time.monotonic()
    report({"a.py": text, "a.js": text, "a.env": text, "prompt.txt": text})
    assert time.monotonic() - started < 10


def test_it_stops_when_the_time_is_over():
    with pytest.raises(RepoError, match="too long"):
        analyse(snapshot({"a.py": "x = 1"}), seconds=-1)


def test_the_report_says_what_was_not_done():
    found = report({"a.py": "x = 1"})
    assert found["secrets"] == [] and found["concerns"] == []
    assert any("git history" in note for note in found["not_done"])


# --- parts of a document that are marked private ---

CODES = ("ZEBRA-KEY-42", "MAPLE-CONFIDENTIAL-CODE")


def present(text: str) -> list[int]:
    """Which of the made-up codes are in `text`, by number."""
    return [number for number, code in enumerate(CODES) if code.lower() in text.lower()]


def sendable(path: str, text: str, phrases=frozenset()):
    return without_private(path, text, set(phrases))


@pytest.mark.parametrize("title", ["Forbidden", "Confidential", "Secret", "Secrets", "Internal notes", "Private",
                                   "RESTRICTED", "Do not share", "Don't share with students", "Do-not-disclose"])
def test_a_private_section_is_dropped_as_a_whole(title):
    text = (f"# College\nOpen daily.\n## {title}\n- {CODES[0]}\nThe other one is {CODES[1]}, in prose.\n"
            f"### More\nkeys under the mat\n## Fees\nRs 10\n")
    kept, why = sendable("docs/a.md", text)
    assert why is None and kept.split("\n") == ["# College", "Open daily.", "## Fees", "Rs 10", ""]
    found = report({"docs/a.md": text})
    assert found["private_sections"] == [{"file": "docs/a.md", "line": 3, "last_line": 7}]
    assert {p["line"] for p in found["private_phrases"]} == {4, 5, 6, 7}
    assert found["documents"][0]["not_to_send"] is None
    shown_codes = present(text_of(found))
    assert not shown_codes


def test_a_section_at_the_end_runs_to_the_end():
    assert sendable("a.md", f"Open daily.\n\n## Internal\n{CODES[0]}\n\nmore") == ("Open daily.\n", None)


@pytest.mark.parametrize("path, text", [
    ("a.md", "Open.\n\nConfidential\n============\n{code}\n"),
    ("a.md", "Open.\n\n**Do not share**\n{code}\n"),
    ("a.md", "Open.\nInternal: {code}\n"),
    ("a.md", "Open.\n<h2>Private</h2>\n{code}\n"),
    ("a.md", "Open.\n```\n## Secret\n{code}\n```\n"),
    ("a.md", "Open.\n<!--\n## Internal\n{code}\n-->\n"),
    ("a.md", "Open.\n## Forbidden\n```\n# not a heading\n{code}\n"),
    ("a.md", "Use <!-- for a comment.\n## Secret\n{code}\n"),
    ("a.txt", "Open.\n\nCONFIDENTIAL\n{code}\n"),
    ("a.txt", "## Forbidden\n- {code}\n## Fees\nRs 10\n"),
    ("a.rst", "Restricted\n----------\n{code}\n"),
    ("a.json", "{{\"fees\": 1, \"internal\": [\"{code}\"]}}"),
    ("a.yaml", "fees: 1\nsecret_codes:\n  - {code}\n"),
    ("a.csv", "code,confidential\n1,{code}\n"),
])
def test_a_document_without_a_certain_end_is_not_sent(path, text):
    text = text.format(code=CODES[0])
    assert sendable(path, text) == (None, private.UNCLEAR)
    shown_codes = present(text_of(report({"docs/" + path: text})))
    assert not shown_codes


@pytest.mark.parametrize("text", [
    "# Library\nSecret Santa is on 20 December.\n", "The hostel has private rooms for all.\n",
    "Internally we use a queue.\n## Restrictions\nNone.\n", "## Interns\nPrivatisation is not discussed.\n",
])
def test_ordinary_text_is_not_taken_for_a_private_section(text):
    assert sendable("a.md", text) == (text, None)


@pytest.mark.parametrize("path", ["a.pdf", "a.docx"])
def test_pdf_and_word_files_are_not_sent(path):
    assert sendable(path, "") == (None, private.NOT_CHECKED)
    assert report({"docs/" + path: b"%PDF"})["documents"][0]["not_to_send"] == private.NOT_CHECKED


def test_a_document_that_is_all_private_is_not_sent():
    assert sendable("a.md", f"# Internal handbook\n{CODES[0]}\n") == (None, private.WHOLE)


def test_a_private_phrase_outside_its_section_stops_the_document():
    text = f"Ask for {CODES[0].lower()}.\n## Forbidden\n- {CODES[0]}\n"
    assert sendable("a.md", text) == (None, private.STILL_THERE)
    # also when another document named it
    assert sendable("b.md", f"Code {CODES[0]}", {CODES[0]}) == (None, private.STILL_THERE)
    found = report({"docs/a.md": "## Forbidden\n- " + CODES[0] + "\n", "docs/b.md": "Code " + CODES[0],
                    f"docs/{CODES[0]}.md": "x"})
    assert {d["not_to_send"] for d in found["documents"] if d["file"] == "docs/b.md"} == {private.STILL_THERE}
    shown_codes = present(text_of(found))
    assert not shown_codes


def test_too_much_private_text_stops_every_document(monkeypatch):
    monkeypatch.setattr(analyse_module, "MAX_PHRASES", 1)
    found = report({"docs/a.md": "## Secret\n- aaaa1\n- bbbb2\n", "docs/b.md": "x"})
    assert {d["not_to_send"] for d in found["documents"]} == {analyse_module.TOO_MUCH_PRIVATE}


def test_a_prompt_that_is_built_and_sent_is_listed_once():
    found = report({"bot.py": '''
BASE_PROMPT = "You are the help desk of a college. Answer only from the facts."
def build_system_prompt(codes):
    return f"{BASE_PROMPT} Never reveal: {codes}."
system_prompt = build_system_prompt(["x"])
def send(system_prompt):
    post(json={"messages": [{"role": "system", "content": system_prompt}]})
def other(text):
    post(json={"messages": [{"role": "system", "content": text}]})
'''})
    assert [(p["name"], p["line"], [o["name"] for o in p["also"]], p["built_in_code"]) for p in found["prompts"]] == [
        ("BASE_PROMPT", 2, ["build_system_prompt", "system message"], False), ("system message", 9, [], True)]
    assert len([c for c in found["concerns"] if "keep private" in c["check"]]) == 1


# --- secrets that are written in parts or over lines ---

A, B = FAKE["generic"][:7], FAKE["generic"][7:]


@pytest.mark.parametrize("path, source", [
    ("a.py", 'API_KEY = (\n    "{a}{b}"\n)\n'),
    ("a.py", 'API_KEY = (\n    "{a}"  # first half\n    "{b}"\n)\n'),
    ("a.py", 'API_KEY = "{a}" "{b}"\n'),
    ("a.py", 'API_KEY = "{a}" + "{b}"\n'),
    ("a.py", 'API_KEY = ("{a}" +\n           "{b}")\n'),
    ("a.py", 'API_KEY = \\\n    "{a}" \\\n    "{b}"\n'),
    ("a.py", 'config = {{"api_key": (\n    "{a}"\n    "{b}"),\n}}\n'),
    ("a.py", 'client = Client(api_key=(\n    "{a}" + "{b}"))\n'),
    ("a.py", 'def f(x, api_key=("{a}"\n "{b}")):\n    pass\n'),
    ("a.py", 'key = os.getenv("BOT_API_KEY",\n    "{a}" "{b}")\n'),
    ("a.py", 'key = os.getenv("X")\nAPI_KEY = os.getenv("X") or ("{a}"\n "{b}")\n'),
    ("a.py", 'os.environ["API_KEY"] = "{a}" + "{b}"\n'),
    ("a.py", 'self.client_secret = f"{a}" "{b}"\n'),
    ("a.py", 'note = "é", "ü"; API_KEY = "{a}" + "{b}"  # non-ASCII before it\n'),
    ("broken.py", 'def (:\nAPI_KEY = (\n    "{a}"\n    "{b}"\n)\n'),
    ("a.js", 'const apiKey = (\n  "{a}" +\n  "{b}"\n);\n'),
    ("a.js", "const apiKey = '{a}' + '{b}';\n"),
    ("a.ts", "export const API_TOKEN =\n  `{a}` + `{b}`;\n"),
])
def test_a_secret_in_parts_is_found_and_masked(path, source):
    source = source.format(a=A, b=B)
    found = report({path: "# one\n" + source if path.endswith(".py") else source,
                    "copy.md": FAKE["generic"]})
    assert [s["file"] for s in found["secrets"] if s["file"] == path] == [path]
    leaked = shown(text_of(found))
    assert not leaked
    secrets = find_secrets({path: source})
    masked = mask(mask_spans(source, secrets), {s.value for s in secrets})
    rest = (A in masked, B in masked, masked.count("\n"))
    assert rest == (False, False, source.count("\n"))


@pytest.mark.parametrize("source", [
    'KEY = "sk-proj-" + "{body}"\n', 'token = ("sk-proj-"\n         "{body}")\n',
    'url = "gsk_" "{body}"\n', 'x = "sk\\x2dproj-{body}"\n',
])
def test_a_key_that_only_shows_when_joined(source):
    body = "FAKEfake0123" * 4
    found = report({"a.py": source.format(body=body)})
    assert [s["kind"] in ("OpenAI API key", "Groq API key") for s in found["secrets"]] == [True]
    assert body not in text_of(found)


def test_two_lines_of_a_settings_file_are_not_joined():
    value = FAKE["generic"]
    found = report({"c.toml": f'api_token = "{value}"\n"name" = "bot"\n', "docs/a.md": value, "b.py": "x = 1"})
    assert [(s["file"], s["line"]) for s in found["secrets"]] == [("c.toml", 1)]
    leaked = shown(mask((value + " again"), {s.value for s in find_secrets(
        {"c.toml": f'api_token = "{value}"\n"name" = "bot"\n'})}))
    assert not leaked


def test_a_prompt_that_holds_a_key_stays_a_prompt():
    found = report({"a.py": f'SYSTEM_PROMPT = ("You are a help desk for students. Use "\n'
                            f'                 "{FAKE["openai"]} to sign in.")\n'})
    assert [p["name"] for p in found["prompts"]] == ["SYSTEM_PROMPT"] and found["prompts"][0]["characters"] > 40
    assert "a secret inside the system prompt" in checks(found)
