"""Finds secrets in the files of a repository and takes them out of every text (T55).

The other checks only ever see the masked texts, so nothing that they return,
raise or log can hold a secret that was found. A secret that no rule here knows
is not found and not masked: "no secrets found" does not mean there are none.
"""

import ast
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
    # Where it is written, if it is not written in one piece: joined from parts.
    span: tuple[int, int] | None = field(default=None, repr=False)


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

# A secret that is known by what stands before it: only the first group is the secret.
_AFTER = (
    ("Bearer token", re.compile(r"(?i:\bbearer)[ \t]{1,8}([A-Za-z0-9._~+/=-]{20,500})")),
    ("storage account key", re.compile(r"(?i:AccountKey)=([A-Za-z0-9+/]{40,500}={0,2})")),
    ("Slack webhook", re.compile(r"hooks\.slack\.com/services/T[A-Za-z0-9]{1,20}/B[A-Za-z0-9]{1,20}/([A-Za-z0-9]{20,100})")),
    ("Discord webhook", re.compile(r"discord(?:app)?\.com/api/webhooks/\d{1,30}/([A-Za-z0-9_-]{40,200})")),
    ("Telegram bot token", re.compile(r"(?<!\d)\d{8,10}:(AA[A-Za-z0-9_-]{30,100})")),
    ("key in a web address", re.compile(
        r"(?i:[?&](?:api[_-]?key|access[_-]?token|client[_-]?secret|secret|token|key))=([A-Za-z0-9._~-]{16,500})")),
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
# The name under which something is kept, such as a browser's storage key, and a
# value made of words joined by . or :, such as "shop.chatHistory". All three
# must hold: the name says where something is kept, it does not speak of a secret,
# an API or signing, and the value is such a name. A key of a known form is found
# by its form, whatever it is called.
_STORAGE_NAME = re.compile(r"(storage|cache|cookie|session)\w*_key$")
_GUARDED_NAME = re.compile(r"secret|passw|token|private|api|auth|encrypt|sign|master|access|account|client")
_WORD = r"(?:[a-z]+(?:[A-Z][a-z]+)*\d{0,2}|[A-Z][a-z]+(?:[A-Z][a-z]+)*\d{0,2}|[A-Z]{2,12}|v?\d{1,2})"
_STORAGE_VALUE = re.compile(rf"{_WORD}(?:[_-]{_WORD})*(?:[.:]{_WORD}(?:[_-]{_WORD})*)+")
# A value that stands for a secret, not one (Q8). Only when that is clear: a random
# key that happens to hold "your", "xxxx" or "example" is a key.
_SHAPED = re.compile(r"<[^<>]*>|\[[^\[\]]*\]|\{[^{}]*\}|[<\[{][A-Za-z_-]*"                # <key>, [key], {key}
                     r"|\$\([^()]*\)|%\w+%"                                      # $(..), %NAME%
                     # A variable: $env:NAME, $NAME, $name, $testKey. Not "$Tr0ub4dor".
                     r"|\$(?:(?i:env|global|script|local):\w+|[A-Z_][A-Z0-9_]*|[a-z_][a-z0-9_]*"
                     r"|[A-Za-z_]+(?:\.[A-Za-z_]+)*)")
_FILLED_LATER = re.compile(r"\$\{[A-Za-z_]|\{\{\s*[A-Za-z_.]|\.\.\.|…|\*\*\*")  # a template or a cut value
_AWS_EXAMPLE = re.compile(r"EXAMPLE(?:KEY)?$")  # how the keys in AWS's documents end
_FIELD = re.compile(r"""\{[A-Za-z0-9_.\[\]'"]*\}""")  # a field of a text that is filled in
# Otherwise every part must be an ordinary word, number or filler, and one must say
# that it is a stand-in.
_FILLER = re.compile(r"[xX*]{3,}|0{3,}")
_ORDINARY = re.compile(r"\d{1,12}|(?:[a-z]+(?:[A-Z][a-z]+)*|[A-Z][a-z]+(?:[A-Z][a-z]+)*|[A-Z]+)\d{0,4}")
_PREFIXES = frozenset("sk pk rk gsk hf ghp gho ghu ghs ghr nvapi xoxb xoxp akia asia aiza aizasy sb aq eyj".split())
_STAND_IN = re.compile(r"\b(?:your|example|change ?(?:me|this)|replace ?(?:me|this|with)?|placeholder[a-z]*"
                       r"|[a-z]{0,8}(?:your|example)[a-z]{0,20}(?:key|token|secret|password|here))\b")
# "REDACTED" is what people write where a secret was taken out. Only when the
# whole value says so: nothing in it but that word and words about keys, and no
# digit, so "Redacted2024" is still a password.
_REDACTION_WORDS = frozenset("redacted api key token secret password client access value live test proj or".split())
_REDACTION = re.compile(r"[A-Za-z*]+(?:[-_.:]+(?:v\d|[A-Za-z*]+))*")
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


def holds_secret(name: str, value: str) -> bool:
    """Whether a setting of this name and value looks like a secret written down."""
    return bool(_secret_name(name)) and len(value) >= 6 and not _placeholder(value)


def _placeholder(value: str) -> bool:
    if _SHAPED.fullmatch(value) or _FILLED_LATER.search(value) or _AWS_EXAMPLE.search(value):
        return True
    if _REDACTION.fullmatch(value):
        said = {word.lower() for word in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", re.sub(r"\bv\d\b", "", value))}
        if "redacted" in said and said <= _REDACTION_WORDS | _PREFIXES:
            return True
    words: list[str] = []
    for part in re.split(r"[-_.\s/:+=]+", value):
        rest = _FILLER.sub("", part)
        if rest and rest.lower() not in _PREFIXES and not (len(rest) <= 30 and _ORDINARY.fullmatch(rest)):
            return False
        words += re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", part)
    return "xxxx" in value.lower() or bool(_STAND_IN.search(" ".join(words).lower()))


def _possible(name: str, value: str, env: bool) -> str | None:
    """The secret part of `value`, given to something called `name`, or None."""
    snake = _secret_name(name)
    if not snake:
        return None
    scheme, _, rest = value.partition(" ")
    if scheme.lower() in ("bearer", "basic", "token") and rest:
        value = rest
    if value.lower() in _DULL or _placeholder(value) or _FIELD.search(value) or "://" in value \
            or any(c.isspace() for c in value):
        return None
    if env:
        return value
    if _STORAGE_NAME.search(snake) and not _GUARDED_NAME.search(snake) and _STORAGE_VALUE.fullmatch(value):
        return None
    if re.fullmatch(r"[A-Z0-9]*_[A-Z0-9_]*", value):  # the name of an environment variable
        return None
    if _PASSWORD_NAME.search(snake):
        return value if len(value) >= 6 else None
    mixed = any(c.isdigit() for c in value) or (value.lower() != value and value.upper() != value)
    return value if len(value) >= 8 and mixed else None


# One quoted text, and what may stand between two that are joined.
_STRING = r"""(?:"(?:[^"\\\n]|\\.){0,500}"|'(?:[^'\\\n]|\\.){0,500}'|`[^`\\\n$]{0,500}`)"""
_PIECE = re.compile(_STRING)


def _joins(gap: str) -> tuple[re.Pattern, re.Pattern]:
    """(name followed by quoted texts, quoted texts alone) joined as `gap` says."""
    named = re.compile(r"""(?<![A-Za-z0-9_.-])["']?([A-Za-z_][A-Za-z0-9_.-]{0,60})["']?[ \t]{0,8}[=:](?!=)"""
                       rf"""[ \t\n(\\]{{0,60}}({_STRING}(?:{gap}{_STRING}){{0,50}})""")
    return named, re.compile(rf"{_STRING}(?:{gap}{_STRING}){{1,50}}")


_PLUS = _joins(r"""[ \t\n\\]{0,40}\+[ \t\n\\]{0,40}""")
# Python also joins texts that only stand next to each other. Elsewhere two such
# texts are usually two different things, such as two lines of a settings file.
_PLUS_OR_NEXT = _joins(r"""[ \t\n\\]{0,40}(?:\+[ \t\n\\]{0,40})?""")


def _name_of(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        return str(node.slice.value)
    return ""


def _constant(node) -> str | None:
    """The text of a string, also one that is added up from parts."""
    parts, waiting = [], [node]
    while waiting:
        item = waiting.pop()
        if isinstance(item, ast.BinOp) and isinstance(item.op, ast.Add):
            waiting += [item.right, item.left]
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            parts.append(item.value)
        elif isinstance(item, ast.JoinedStr) and all(isinstance(v, ast.Constant) for v in item.values):
            parts += [str(v.value) for v in item.values]  # f"..." with nothing to fill in
        else:
            return None
    return "".join(parts)


def _python_strings(text: str):
    """(name it is given to or "", value, start, end) of the strings of a Python
    file, as Python would build them."""
    tree = ast.parse(text)
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    columns: dict[int, list[int] | None] = {}

    def position(line: int, column: int) -> int:
        # Python counts a column in bytes of UTF-8.
        if line not in columns:
            end = starts[line] if line < len(starts) else len(text)
            content = text[starts[line - 1]:end]
            columns[line] = None
            if not content.isascii():
                sizes = [0]
                for char in content:
                    sizes.append(sizes[-1] + len(char.encode("utf-8", "replace")))
                columns[line] = sizes
        sizes = columns[line]
        return starts[line - 1] + (column if sizes is None else bisect_right(sizes, column) - 1)

    def at(node, name: str, value: str):
        return name, value, position(node.lineno, node.col_offset), position(node.end_lineno, node.end_col_offset)

    inner: set[int] = set()  # parts of a larger string
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr) or isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            inner.update(id(child) for child in ast.iter_child_nodes(node))
        given: list[tuple[str, ast.expr]] = []
        if isinstance(node, ast.Assign):
            given = [(_name_of(target), node.value) for target in node.targets]
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            given = [(_name_of(node.target), node.value)]
        elif isinstance(node, ast.Dict):
            given = [(k.value, v) for k, v in zip(node.keys, node.values)
                     if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        elif isinstance(node, ast.keyword) and node.arg:
            given = [(node.arg, node.value)]
        elif isinstance(node, ast.arguments):
            positional = node.posonlyargs + node.args
            given = [(a.arg, d) for a, d in zip(positional[len(positional) - len(node.defaults):], node.defaults)]
            given += [(a.arg, d) for a, d in zip(node.kwonlyargs, node.kw_defaults) if d is not None]
        elif isinstance(node, ast.Call) and _name_of(node.func) in ("getenv", "get") and len(node.args) == 2 \
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            given = [(node.args[0].value, node.args[1])]
        for name, expression in given:
            choices = expression.values if isinstance(expression, ast.BoolOp) else [expression]
            for choice in choices:
                value = _constant(choice)
                if name and value is not None:
                    yield at(choice, name, value)
        if id(node) not in inner and isinstance(node, (ast.Constant, ast.BinOp, ast.JoinedStr)):
            value = _constant(node)
            if value is not None and len(value) >= 8:
                yield at(node, "", value)


def _pattern_strings(text: str, joins: tuple):
    """The same with patterns, for any other file: quoted texts joined by +, also
    over lines and in brackets."""
    named, chain = joins
    def joined(chain: str) -> str:
        return "".join(piece[1:-1] for piece in _PIECE.findall(chain))

    for match in named.finditer(text):
        yield match.group(1), joined(match.group(2)), match.start(2), match.end(2)
    for match in chain.finditer(text):
        yield "", joined(match.group()), match.start(), match.end()


def _joined_in(path: str, text: str) -> list[Secret]:
    """Secrets that show only when a string is put together."""
    try:
        strings = list(_python_strings(text)) if path.lower().endswith(".py") else list(_pattern_strings(text, _PLUS))
    except Exception:  # a file that Python cannot read
        strings = list(_pattern_strings(text, _PLUS_OR_NEXT))
    env = is_committed_env(path)
    secrets = []
    for name, value, start, end in strings:
        found = [(kind, secret) for _, kind, secret in _found_in("", value)]
        if name and (secret := _possible(name, value, env)):
            found.append(("possible secret", secret))
        for kind, secret in found:
            if secret in text[start:end]:  # in one piece: masking the value keeps the text around it
                at, span = text.find(secret, start), None
            else:
                at, span = start, (start, end)
            secrets.append(Secret(kind, path, text.count("\n", 0, at) + 1, secret, span))
    return secrets


def mask_spans(text: str, secrets: list[Secret]) -> str:
    """`text` with every secret that is put together from parts replaced as a
    whole. The number of lines stays."""
    out, done = [], 0
    for start, end in sorted({s.span for s in secrets if s.span}):
        if start < done:
            done = max(done, end)
            continue
        out += [text[done:start], f'"{MASK}"', "\n" * text.count("\n", start, end)]
        done = end
    out.append(text[done:])
    return "".join(out)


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
            if not _placeholder(value):
                found.append((match.start(), kind, value))
    for kind, pattern in _AFTER:
        for match in pattern.finditer(text):
            value = match.group(1)
            # A digit and a letter: words such as "authentication-is-required" are not a key.
            if (any(c.isdigit() for c in value) and any(c.isalpha() for c in value)
                    and not _placeholder(value)):
                found.append((match.start(1), kind, value))
    for match in _URL.finditer(text):
        password = match.group(2)  # up to the last @, so one in the password does not end it
        if len(password) >= 4 and password.lower() not in _DULL and not _placeholder(password):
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
        for secret in _joined_in(path, text):  # first: they cover more than one part
            begin, stop = secret.span or (None, None)
            if begin is None:
                begin = text.find(secret.value, starts[secret.line - 1])
                stop = begin + len(secret.value)
            if not any(begin < end and other < stop for other, end in taken):
                taken.append((begin, stop))
                secrets.append(secret)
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
        if not value:
            continue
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
