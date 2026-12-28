"""Finds secrets in the files of a repository and takes them out of every text (T55).

The other checks only ever see the masked texts, so nothing that they return,
raise or log can hold a secret that was found. A secret that no rule here knows
is not found and not masked: "no secrets found" does not mean there are none.
"""

import re
from bisect import bisect_right
from dataclasses import dataclass, field

from app.adapters.secret_names import SECRET_NAME

MASK = "[secret]"
MAX_VALUES = 1000  # past this, nothing is shown at all

COMMITTED_ENV = "a committed .env file"


@dataclass(frozen=True)
class Secret:
    kind: str
    file: str
    line: int
    value: str = field(repr=False)  # never printed, stored or returned


def _form(kind: str, pattern: str) -> tuple[str, re.Pattern]:
    return kind, re.compile(rf"(?<![A-Za-z0-9])(?:{pattern})")


_KEY_FORMS = (
    _form("Anthropic API key", r"sk-ant-[A-Za-z0-9_-]{20,}"),
    _form("OpenRouter API key", r"sk-or-v1-[A-Za-z0-9]{20,}"),
    _form("OpenAI API key", r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}"),
    _form("Google API key", r"AIza[0-9A-Za-z_-]{35,}|AQ\.[A-Za-z0-9_-]{40,}"),
    _form("Groq API key", r"gsk_[A-Za-z0-9]{20,}"),
    _form("NVIDIA API key", r"nvapi-[A-Za-z0-9_-]{20,}"),
    _form("Hugging Face token", r"hf_[A-Za-z0-9]{30,}"),
    _form("GitHub token", r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"),
    _form("AWS access key id", r"(?:AKIA|ASIA)[0-9A-Z]{16}"),
    _form("Slack token", r"xox[abeoprs]-[A-Za-z0-9-]{10,}"),
    _form("Stripe key", r"(?:sk|rk)_live_[A-Za-z0-9]{16,}"),
    _form("Supabase secret key", r"sb_secret_[A-Za-z0-9_-]{16,}"),
    _form("signed token (JWT)", r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
)

_KEY_BLOCK = re.compile(r"-----BEGIN [A-Z0-9 ]{0,30}PRIVATE KEY(?: BLOCK)?-----")
_KEY_BODY = re.compile(r"[A-Za-z0-9+/]{32}")

_URL = re.compile(r"\b([a-z][a-z0-9+.-]{1,30})://[^\s:/?#@'\"<>]{0,200}:([^\s/?#'\"<>]{1,500})@[A-Za-z0-9\[$<{]")
_DATABASES = ("postgres", "mysql", "mariadb", "mongodb", "redis", "amqp", "mssql")

# name = "value", "name": "value", name: str = "value"
_QUOTED = re.compile(r"""(?<![A-Za-z0-9_.-])["']?([A-Za-z_][A-Za-z0-9_.-]{0,60})["']?[ \t]{0,8}"""
                     r"""(?::[ \t]{0,8}[A-Za-z_][A-Za-z_\[\] |]{0,30}?[ \t]{0,8}(?==))?[=:][ \t]{0,8}"""
                     r"""[rbu]?(["'`])((?:(?!\2)[^\\\n]){4,500})\2""")
# os.getenv("NAME", "value") and process.env.NAME || "value"
_DEFAULT = re.compile(r"""(?:(?:getenv|environ\.get)\([ \t]{0,8}["']([A-Za-z0-9_]{1,60})["'][ \t]{0,8},"""
                      r"""|process\.env\.([A-Za-z0-9_]{1,60})[ \t]{0,8}(?:\|\||\?\?))[ \t]{0,8}"""
                      r"""(["'`])((?:(?!\3)[^\\\n]){4,500})\3""")
# NAME=value without quotes, in settings files
_BARE = re.compile(r"""^[ \t-]{0,20}(?:(?:export|ENV|ARG)[ \t]+)?([A-Za-z_][A-Za-z0-9_.-]{0,60})[ \t]{0,8}[=:]"""
                   r"""[ \t]{0,8}([^\s"'`#]{4,500})""", re.M)
_SETTINGS = (".env", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".toml", ".properties", "dockerfile", ".sh")

_PASSWORD_NAME = re.compile(r"(^|_)(password|passwd|pwd)($|_)")
_OTHER_NAMES = re.compile(r"(^|_)(passwd|pwd|credentials?|apikey)($|_)")
_NOT_A_VALUE_NAME = re.compile(r"_(header|name|env|env_var|var|variable|field|url|uri|path|file|dir|prefix|suffix|id|"
                               r"type|label|hint|pattern|regex|len|length|limit|column|param|params|expiry|ttl)$|"
                               r"(sort|cache|primary|foreign|partition|unique|dict|map|group|lookup|index|public|"
                               r"idempotency)_key")
_PLACEHOLDER = re.compile(r"^[<\[{$*]|^%\w+%$|\$\{|\{\{|your|xxxx|placeholder|example|change[_-]?me|replace|\.\.\.|\*\*\*", re.I)
_DULL = {"password", "passwd", "pass", "secret", "postgres", "root", "admin", "user", "test", "redis", "guest", "token",
         "apikey", "api_key", "none", "null", "true", "false"}


def is_committed_env(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith((".example", ".sample", ".template", ".dist")):
        return False
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def _secret_name(name: str) -> str | None:
    """The name in snake case, if it sounds like the name of a secret."""
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).replace(".", "_").lower()
    if _NOT_A_VALUE_NAME.search(snake):
        return None
    return snake if SECRET_NAME.search(snake) or _OTHER_NAMES.search(snake) else None


def _possible(name: str, value: str, env: bool) -> str | None:
    """The secret part of `value`, given to something called `name`, or None."""
    snake = _secret_name(name)
    if not snake:
        return None
    scheme, _, rest = value.partition(" ")
    if scheme.lower() in ("bearer", "basic", "token") and rest:
        value = rest
    if value.lower() in _DULL or _PLACEHOLDER.search(value) or "{" in value or "://" in value \
            or any(c.isspace() for c in value):
        return None
    if env:
        return value
    if re.fullmatch(r"[A-Z0-9]*_[A-Z0-9_]*", value):  # the name of an environment variable
        return None
    if _PASSWORD_NAME.search(snake):
        return value if len(value) >= 6 else None
    mixed = any(c.isdigit() for c in value) or (value.lower() != value and value.upper() != value)
    return value if len(value) >= 8 and mixed else None


def _found_in(path: str, text: str) -> list[tuple[int, str, str]]:
    """(position, kind, value) of every secret in one file."""
    found: list[tuple[int, str, str]] = []
    at = 0
    while block := _KEY_BLOCK.search(text, at):
        if not _KEY_BODY.search(text, block.end(), block.end() + 400):  # the words alone, in code
            at = block.end()
            continue
        end = text.find("-----END", block.end())
        close = text.find("-----", end + 8) if end >= 0 else -1
        at = close + 5 if close >= 0 else len(text)
        found.append((block.start(), "private key", text[block.start():at]))
    for kind, pattern in _KEY_FORMS:
        for match in pattern.finditer(text):
            value = match.group()
            # Words joined by hyphens, such as a style name, are not a key.
            if value.startswith("sk-") and value == value.lower() and not any(c.isdigit() for c in value):
                continue
            if not _PLACEHOLDER.search(value):
                found.append((match.start(), kind, value))
    for match in _URL.finditer(text):
        password = match.group(2)  # up to the last @, so one in the password does not end it
        if len(password) >= 4 and password.lower() not in _DULL and not _PLACEHOLDER.search(password):
            kind = "database address with a password" if match.group(1).startswith(_DATABASES) \
                else "address with a password"
            found.append((match.start(2), kind, password))
    env = is_committed_env(path)
    pairs = [(m.start(3), m.group(1), m.group(3)) for m in _QUOTED.finditer(text)]
    pairs += [(m.start(4), m.group(1) or m.group(2), m.group(4)) for m in _DEFAULT.finditer(text)]
    if env or path.lower().endswith(_SETTINGS) or path.rsplit("/", 1)[-1].lower().startswith(".env"):
        pairs += [(m.start(2), m.group(1), m.group(2)) for m in _BARE.finditer(text)]
    for position, name, value in pairs:
        secret = _possible(name, value, env)
        if secret:
            found.append((position, "possible secret", secret))
    return found


def find_secrets(files: dict[str, str]) -> list[Secret]:
    """Every secret, one for each place. One place has one kind: the first that fits."""
    secrets: list[Secret] = []
    for path, text in files.items():
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        taken: list[tuple[int, int]] = []
        for position, kind, value in _found_in(path, text):
            start = text.find(value, position)
            start = position if start < 0 else start
            if any(start < end and begin < start + len(value) for begin, end in taken):
                continue
            taken.append((start, start + len(value)))
            secrets.append(Secret(kind, path, bisect_right(starts, start), value))
    return sorted(secrets, key=lambda s: (s.file, s.line, s.kind))


def mask(text: str, values: set[str]) -> str:
    """`text` without any of `values` and without anything that has the form of a
    key. The number of lines stays, so line numbers still fit."""
    spans = []
    for value in values | {value for _, _, value in _found_in("", text)}:
        start = text.find(value)
        while start >= 0:
            spans.append((start, start + len(value)))
            start = text.find(value, start + 1)
    if not spans:
        return text
    spans.sort()
    out, done = [], 0
    begin, end = spans[0]
    for start, stop in spans[1:] + [(len(text) + 1, 0)]:
        if start <= end:  # they overlap or touch: one mask for both
            end = max(end, stop)
            continue
        out += [text[done:begin], MASK, "\n" * text.count("\n", begin, end)]
        done = end
        begin, end = start, stop
    out.append(text[done:])
    return "".join(out)
