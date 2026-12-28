"""What the code of a repository says, read without running it (T55).

Python is read with Python's own parser. JavaScript and TypeScript are read with
patterns, which find less. Every text that comes here is already masked. What is
collected here are leads: analyse.py turns them into the report.
"""

import ast
import json
import re
import tomllib
from dataclasses import dataclass, field

import yaml

MIN_PROMPT = 40  # shorter text in a variable called "prompt" is not a prompt
MAX_CONFIG = 200_000  # a larger YAML or JSON file is not a settings file
MAX_NODES = 20_000  # of one settings file: aliases of YAML can repeat without end

SETTINGS = ("model", "temperature", "max_tokens", "max_completion_tokens", "max_output_tokens", "top_p")
_LENGTH_SETTINGS = ("max_tokens", "max_completion_tokens", "max_output_tokens")
_PROMPT_ARGUMENTS = ("system", "instructions", "system_instruction", "system_prompt")
_PROMPT_NAME = re.compile(r"prompt|system|instruction", re.I)
_USER_NAME = re.compile(r"user|judge|human", re.I)
_MODEL_ID = re.compile(r"(?=.*(\d|gpt|claude|gemini|llama|qwen|mistral|mixtral|gemma|deepseek|command))"
                       r"[A-Za-z0-9][A-Za-z0-9._:/-]{2,80}")
_USER_TEXT = re.compile(r"^(message|msg|question|query|user_input|user_message|user_text|user_question|text)$")
_HOSTS = {"api.openai.com": "OpenAI", "api.anthropic.com": "Anthropic", "generativelanguage.googleapis.com": "Google",
          "api.groq.com": "Groq", "openrouter.ai": "OpenRouter", "api.mistral.ai": "Mistral", "api.cohere.com": "Cohere",
          "integrate.api.nvidia.com": "NVIDIA", "api.together.xyz": "Together", "localhost:11434": "Ollama",
          "api.elevenlabs.io": "ElevenLabs", "api.sarvam.ai": "Sarvam", "google.serper.dev": "Serper"}
_NO_LANGUAGE_MODEL = {"ElevenLabs", "Serper"}  # speech and search: no max_tokens or prompt to look for
LIBRARIES = {"openai": "OpenAI", "anthropic": "Anthropic", "google-genai": "Google", "google-generativeai": "Google",
             "@google/genai": "Google", "@google/generative-ai": "Google", "@anthropic-ai/sdk": "Anthropic",
             "groq": "Groq", "groq-sdk": "Groq", "mistralai": "Mistral", "cohere": "Cohere", "ollama": "Ollama",
             "elevenlabs": "ElevenLabs", "@elevenlabs/elevenlabs-js": "ElevenLabs", "sarvamai": "Sarvam",
             "litellm": "", "langchain": "", "langgraph": "", "llama-index": "", "haystack-ai": "", "semantic-kernel": "",
             "ai": "", "fastapi": "", "flask": "", "django": "", "express": "", "next": "", "streamlit": "",
             "gradio": "", "chainlit": "", "mcp": "", "chromadb": "", "faiss-cpu": "", "pinecone": "",
             "qdrant-client": "", "sentence-transformers": "", "slowapi": "", "express-rate-limit": ""}


@dataclass
class Found:
    libraries: list = field(default_factory=list)  # (name, file)
    services: dict = field(default_factory=dict)  # name: file
    prompts: list = field(default_factory=list)  # {file, line, name, text or None, ref}
    made: set = field(default_factory=set)  # (file, variable, function that returns its value)
    settings: list = field(default_factory=list)  # (setting, value, file, line)
    tools: list = field(default_factory=list)  # {name, file, line, words}
    routes: list = field(default_factory=list)  # {file, line, method, path, inputs, outputs, login, bounded}
    concerns: list = field(default_factory=list)  # (check, file, line)
    seen: set = field(default_factory=set)  # "model call", "max_tokens", "timeout", "rate limit", "length limit", "login"

    def prompt(self, file: str, line: int, name: str, text: str | None, ref: str = "") -> None:
        if not any((p["file"], p["line"]) == (file, line) or (text and p["text"] == text) for p in self.prompts):
            self.prompts.append({"file": file, "line": line, "name": name, "text": text, "ref": ref})

    def setting(self, name: str, value, file: str, line: int) -> None:
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return
        if not isinstance(value, str) and not -1e12 < value < 1e12:  # not a number that can be sent
            return
        if name == "model" and not (isinstance(value, str) and _MODEL_ID.fullmatch(value)):
            return
        if name != "model" and not isinstance(value, (int, float)):
            return
        if not any(seen[:3] == (name, value, file) for seen in self.settings):
            self.settings.append((name, value, file, line))


# --- Python -----------------------------------------------------------------

def _name(node) -> str:
    """The last part of a name: `a.b.c` gives "c"."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _text(node, names: dict, inserted: set, depth: int = 0) -> str | None:
    """The text that an expression builds, with {…} for what only running it
    would tell. The names that are put into it are collected in `inserted`."""
    if depth > 20:
        return None
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                inserted.add(_name(value.value))
                parts.append(_text(value.value, names, inserted, depth + 1) or "{…}")
            else:
                parts.append(str(value.value))
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = (_text(side, names, inserted, depth + 1) for side in (node.left, node.right))
        if left is None and right is None:
            return None
        for side, found in ((node.left, left), (node.right, right)):
            if found is None:
                inserted.add(_name(side))
        return (left or "{…}") + (right or "{…}")
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.Call):
        called = _name(node.func)
        if called == "format" and isinstance(node.func, ast.Attribute):
            inserted.update(_name(a) for a in [*node.args, *(k.value for k in node.keywords)])
            return _text(node.func.value, names, inserted, depth + 1)
        if called in ("strip", "lstrip", "rstrip") and isinstance(node.func, ast.Attribute):
            return _text(node.func.value, names, inserted, depth + 1)
        if called == "dedent" and node.args:
            return _text(node.args[0], names, inserted, depth + 1)
        if called == "join" and node.args and isinstance(node.args[0], (ast.List, ast.Tuple)):
            parts = [_text(item, names, inserted, depth + 1) for item in node.args[0].elts]
            return "\n".join(p or "{…}" for p in parts) if any(parts) else None
    return None


def _value(node, numbers: dict):
    """A constant, also through a name, a default of os.getenv or float(...)."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return numbers.get(node.id)
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        return _value(node.values[-1], numbers)
    if isinstance(node, ast.Call):
        if _name(node.func) in ("getenv", "get") and len(node.args) == 2:
            return _value(node.args[1], numbers)
        if _name(node.func) in ("int", "float", "str") and len(node.args) == 1:
            found = _value(node.args[0], numbers)
            try:
                return {"int": int, "float": float, "str": str}[_name(node.func)](found)
            except (TypeError, ValueError):
                return None
    return None


def _assignments(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                yield _name(target), node.value, node.lineno
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            yield _name(node.target), node.value, node.lineno


def _words(node) -> str:
    """Every name and text inside a node, to search in."""
    words = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            words.append(child.value)
        elif isinstance(child, (ast.Name, ast.Attribute)):
            words.append(_name(child))
        elif isinstance(child, ast.arg):
            words.append(child.arg)
    return " ".join(words)


_LOGIN = re.compile(r"auth|api_?key|token|current_user|require_|verify|login|session|bearer|apikeyheader", re.I)
_SECURITY_CLASSES = {"APIKeyHeader", "APIKeyQuery", "APIKeyCookie", "HTTPBearer", "HTTPBasic", "HTTPDigest",
                     "OAuth2PasswordBearer", "OAuth2AuthorizationCodeBearer"}


def _models(tree) -> dict:
    """Classes with typed fields: {name: {field: whether its length is limited}}."""
    models = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            fields = {item.target.id: bool(re.search(r"max_length|constr|MaxLen", ast.dump(item)))
                      for item in node.body
                      if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)}
            if fields:
                models[node.name] = fields
    return models


_ROUTERS = {"APIRouter": "prefix", "Blueprint": "url_prefix"}
_INCLUDES = {"include_router": "prefix", "register_blueprint": "url_prefix"}


def _keyword(call: ast.Call, name: str) -> str:
    value = next((k.value for k in call.keywords if k.arg == name), None)
    return value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) else ""


def _module_file(module: str, files: set[str]) -> str | None:
    """The file of a dotted module name, wherever the package starts."""
    tail = module.replace(".", "/")
    for leaf in (f"{tail}.py", f"{tail}/__init__.py"):
        found = sorted((f for f in files if f == leaf or f.endswith("/" + leaf)), key=len)
        if found:
            return found[0]
    return None


def router_prefixes(texts: dict[str, str]) -> dict[tuple[str, str], str]:
    """{(file, variable of a router): what stands before the paths of its routes},
    from the router itself and from where it is included, also in another file."""
    own: dict[tuple, str] = {}
    included: dict[tuple, tuple] = {}  # child: (parent, prefix of the call)
    files = set(texts)
    for file, text in texts.items():
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue  # said where the file is checked
        names, modules = {}, {}  # alias: (file, variable); alias: file of a module
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    folder = file.split("/")[:-node.level]
                    base = ".".join([*folder, *([base] if base else [])])
                for alias in node.names:
                    name = alias.asname or alias.name
                    inner = _module_file(f"{base}.{alias.name}" if base else alias.name, files)
                    if inner:
                        modules[name] = inner
                    elif base and (outer := _module_file(base, files)):
                        names[name] = (outer, alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if inner := _module_file(alias.name, files):
                        modules[alias.asname or alias.name] = inner
        for name, value, _ in _assignments(tree):
            if isinstance(value, ast.Call) and _name(value.func) in _ROUTERS:
                own[(file, name)] = _keyword(value, _ROUTERS[_name(value.func)])
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in _INCLUDES and node.args):
                continue
            child, target = None, node.args[0]
            if isinstance(target, ast.Name):
                child = names.get(target.id, (file, target.id))
            elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) \
                    and target.value.id in modules:
                child = (modules[target.value.id], target.attr)
            if child:
                parent = (file, _name(node.func.value))
                included.setdefault(child, (parent, _keyword(node, _INCLUDES[node.func.attr])))

    def full(key: tuple, depth: int = 0) -> str:
        parent, prefix = included.get(key, (None, ""))
        above = full(parent, depth + 1) if parent and depth < 5 else ""
        return (above + prefix + own.get(key, ""))[:300]

    return {key: full(key) for key in {*own, *included}}


def _route(node, file: str, models: dict, guards: set, found: Found, prefixes: dict) -> None:
    for decorator in node.decorator_list:
        if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                and decorator.args and isinstance(decorator.args[0], ast.Constant)
                and isinstance(decorator.args[0].value, str)):
            continue
        prefix = prefixes.get((file, _name(decorator.func.value)), "")
        kind, written = decorator.func.attr, decorator.args[0].value
        if not (written.startswith("/") or (written == "" and prefix)):
            continue
        path = prefix.rstrip("/") + written if prefix else written
        if kind in ("route", "api_route"):
            listed = next((k.value for k in decorator.keywords if k.arg == "methods"), None)
            methods = [c.value for c in listed.elts if isinstance(c, ast.Constant)] \
                if isinstance(listed, (ast.List, ast.Tuple)) else ["GET"]
        elif kind in ("get", "post", "put", "patch", "delete", "websocket"):
            methods = [kind.upper()]
        else:
            continue
        inputs: dict[str, bool] = {}
        login = False
        arguments = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
        for argument in arguments:
            annotation = argument.annotation
            for part in ast.walk(annotation) if annotation is not None else ():
                inputs.update(models.get(_name(part), {}))
        for default in [*node.args.defaults, *node.args.kw_defaults,
                        *(a.annotation for a in arguments), *decorator.keywords]:
            if default is None:
                continue
            words = ast.dump(default)
            if re.search(r"'(Depends|Security|Header|HTTPBearer|APIKeyHeader)'", words) \
                    and (_LOGIN.search(words) or any(_name(part) in guards for part in ast.walk(default))):
                login = True
        body = ast.Module(body=node.body, type_ignores=[])
        if re.search(r"authorization|x-api-key|HTTP_40[13]|status_code=40[13]|compare_digest", ast.dump(body), re.I):
            login = True
        # What a request without a model holds, and what comes back.
        outputs: list[str] = []
        for child in ast.walk(body):
            if isinstance(child, ast.Call) and _name(child.func) == "get" and child.args \
                    and isinstance(child.args[0], ast.Constant) and isinstance(child.func, ast.Attribute) \
                    and _name(child.func.value) in ("body", "data", "payload", "json"):
                inputs.setdefault(str(child.args[0].value), False)
            if isinstance(child, ast.Return) and child.value is not None:
                value = child.value
                if isinstance(value, ast.Call) and _name(value.func) in models:
                    outputs += models[_name(value.func)]
                for part in ast.walk(value):
                    if isinstance(part, ast.Dict):
                        outputs += [k.value for k in part.keys if isinstance(k, ast.Constant)]
        for keyword in decorator.keywords:
            if keyword.arg == "response_model":
                outputs += models.get(_name(keyword.value), {})
        for method in methods:
            found.routes.append({"file": file, "line": node.lineno, "method": str(method).upper(), "path": path,
                                 "inputs": inputs, "outputs": list(dict.fromkeys(map(str, outputs))), "login": login})


def shared_names(text: str, shared: dict, models: dict, guards: set) -> None:
    """The texts in variables, the request shapes and the login checks of one
    Python file, for the files that use them."""
    tree = ast.parse(text)
    for name, value, _ in _assignments(tree):
        if isinstance(value, ast.Call) and _name(value.func) in _SECURITY_CLASSES:
            guards.add(name)
        built = _text(value, shared, set())
        if built is not None:
            shared.setdefault(name, built)
    models.update(_models(tree))


def python_file(file: str, text: str, found: Found, shared: dict, models: dict, guards: set,
                prefixes: dict | None = None) -> None:
    """`shared`, `models` and `guards` are what shared_names found in all files,
    and `prefixes` what router_prefixes did."""
    tree = ast.parse(text)
    names: dict = {}
    numbers: dict = {}
    for name, value, _ in _assignments(tree):
        constant = _value(value, numbers)
        if constant is not None:
            numbers.setdefault(name, constant)
        built = _text(value, names, set())
        if built is not None:
            names.setdefault(name, built)
    everywhere = {**shared, **names}

    def prompt(node, line: int, label: str) -> None:
        inserted: set = set()
        built = _text(node, everywhere, inserted)
        if any(_USER_TEXT.match(name) for name in inserted):
            found.concerns.append(("user text joined into the system prompt", file, line))
        # Only placeholders and marks between them: the prompt is built when the code runs.
        written = built and any(c.isalnum() for c in built.replace("{\u2026}", ""))
        found.prompt(file, line, label, built.strip() if written else None,
                     node.id if isinstance(node, ast.Name) else "")

    for name, value, line in _assignments(tree):
        if isinstance(value, ast.Call):
            found.made.add((file, name, _name(value.func)))
        if _PROMPT_NAME.search(name) and not _USER_NAME.search(name):
            inserted: set = set()
            built = _text(value, everywhere, inserted)
            if built and len(built.strip()) >= MIN_PROMPT:
                prompt(value, getattr(value, "lineno", line), name)
        lower = name.lower()
        if "model" in lower:
            found.setting("model", _value(value, numbers), file, line)
        for setting in SETTINGS[1:]:
            if lower == setting:
                found.setting(setting, _value(value, numbers), file, line)
                if setting in _LENGTH_SETTINGS:
                    found.seen.add("max_tokens")
        if name == "DEBUG" and isinstance(value, ast.Constant) and value.value is True:
            found.concerns.append(("debug mode on", file, line))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for module in modules:
                library = {"google": "", "mistralai": "mistralai"}.get(module.split(".")[0], module.split(".")[0])
                if LIBRARIES.get(library):
                    found.services.setdefault(LIBRARIES[library], file)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for host, service in _HOSTS.items():
                if host in node.value and len(node.value) < 300:
                    found.services.setdefault(service, file)
                    if service not in _NO_LANGUAGE_MODEL:
                        found.seen.add("model call")
        elif isinstance(node, ast.Dict):
            entries = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)}
            role = entries.get("role")
            if isinstance(role, ast.Constant) and role.value in ("system", "developer") and "content" in entries:
                content = entries["content"]
                # A variable of another file that is listed where it is defined.
                elsewhere = isinstance(content, ast.Name) and content.id not in names \
                    and _PROMPT_NAME.search(content.id) and not _USER_NAME.search(content.id) \
                    and len(shared.get(content.id, "").strip()) >= MIN_PROMPT
                if not elsewhere:
                    prompt(content, node.lineno, "system message")
            if "messages" in entries or "contents" in entries:
                found.seen.add("model call")
            for key, value in entries.items():
                if key in SETTINGS:
                    found.setting(key, _value(value, numbers), file, value.lineno)
                    if key in _LENGTH_SETTINGS:
                        found.seen.add("max_tokens")
                if key in ("system", "systemInstruction") and ("messages" in entries or "contents" in entries):
                    prompt(value, value.lineno, str(key))
            _tool(entries, file, node, found)
        elif isinstance(node, ast.Call):
            keywords = {k.arg: k.value for k in node.keywords if k.arg}
            called = _name(node.func)
            if "messages" in keywords or called in ("generate_content", "invoke", "ainvoke"):
                found.seen.add("model call")
            for key, value in keywords.items():
                if key in SETTINGS:
                    found.setting(key, _value(value, numbers), file, value.lineno)
                if key in _LENGTH_SETTINGS:
                    found.seen.add("max_tokens")
                if "timeout" in key.lower():
                    found.seen.add("timeout")
                if key in _PROMPT_ARGUMENTS:
                    built = _text(value, everywhere, set())
                    if built and len(built.strip()) >= MIN_PROMPT:
                        prompt(value, value.lineno, key)
                if key == "debug" and isinstance(value, ast.Constant) and value.value is True:
                    found.concerns.append(("debug mode on", file, node.lineno))
                if key == "dependencies" and called in ("FastAPI", "APIRouter", "include_router") \
                        and _LOGIN.search(_words(value)):
                    found.seen.add("login")
            if called == "add_middleware" and node.args and _LOGIN.search(_name(node.args[0])):
                found.seen.add("login")
            origins = keywords.get("allow_origins")
            if isinstance(origins, ast.Name):
                origins = next((v for n, v, _ in _assignments(tree) if n == origins.id), None)
            if (isinstance(origins, (ast.List, ast.Tuple))
                    and any(isinstance(o, ast.Constant) and o.value == "*" for o in origins.elts)) \
                    or isinstance(keywords.get("allow_origin_regex"), ast.Constant) \
                    and keywords["allow_origin_regex"].value == ".*":
                found.concerns.append(("CORS open to every site", file, node.lineno))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _route(node, file, models, guards, found, prefixes or {})
            marks = [_name(d.func if isinstance(d, ast.Call) else d) for d in node.decorator_list]
            if any(mark in ("tool", "function_tool") for mark in marks):
                found.tools.append({"name": node.name, "file": file, "line": node.lineno,
                                    "words": f"{node.name} {ast.get_docstring(node) or ''} "
                                             f"{' '.join(a.arg for a in node.args.args)}"})
            if "prompt" in node.name.lower() and not _USER_NAME.search(node.name):
                for child in ast.walk(node):
                    if isinstance(child, ast.Return) and child.value is not None:
                        inserted: set = set()
                        built = _text(child.value, everywhere, inserted)
                        if built and len(built.strip()) >= MIN_PROMPT:
                            prompt(child.value, child.lineno, node.name)


def _tool(entries: dict, file: str, node, found: Found) -> None:
    """A tool definition in the form of OpenAI, Anthropic or MCP."""
    name = entries.get("name")
    if isinstance(name, ast.Constant) and isinstance(name.value, str) \
            and any(k in entries for k in ("parameters", "input_schema", "inputSchema")):
        found.tools.append({"name": name.value, "file": file, "line": node.lineno, "words": _words(node)})


# --- JavaScript and TypeScript -----------------------------------------------

_STRING = r"""(`(?:[^`\\]|\\.){0,20000}`|"(?:[^"\\\n]|\\.){0,20000}"|'(?:[^'\\\n]|\\.){0,20000}')"""
_JS_PROMPT = re.compile(r"\b(?:const|let|var)\s{1,8}([A-Za-z0-9_]{0,40}?(?:[Pp]rompt|PROMPT|[Ss]ystem|SYSTEM|"
                        r"[Ii]nstructions|INSTRUCTIONS)[A-Za-z0-9_]{0,40}?)\s{0,8}(?::\s{0,8}string\s{0,8})?=\s{0,8}" + _STRING)
_JS_MESSAGE = re.compile(r"""\brole\s{0,8}:\s{0,8}["'](?:system|developer)["']\s{0,8},\s{0,8}content\s{0,8}:\s{0,8}"""
                         r"(?:" + _STRING + r"|([A-Za-z_][A-Za-z0-9_.]{0,60}))")
_JS_ARGUMENT = re.compile(r"\b(system|instructions|systemInstruction)\s{0,8}:\s{0,8}" + _STRING)
_JS_SETTING = re.compile(r"""\b(model|temperature|max_tokens|maxTokens|maxOutputTokens|top_p|topP)\s{0,8}:\s{0,8}"""
                         r"""(["'`][^"'`\n]{1,80}["'`]|[0-9]{1,9}(?:\.[0-9]{1,9})?)""")
_JS_ROUTE = re.compile(r"""\b(?:app|router|server)\.(post|get|put|patch|delete)\(\s{0,8}["'`](/[^"'`\n]{0,200})["'`]""")
_JS_NAMES = {"maxTokens": "max_tokens", "maxOutputTokens": "max_output_tokens", "topP": "top_p"}


def script_file(file: str, text: str, found: Found) -> None:
    def line(match) -> int:
        return text.count("\n", 0, match.start()) + 1

    for match in _JS_PROMPT.finditer(text):
        if not _USER_NAME.search(match.group(1)) and len(match.group(2)) > MIN_PROMPT:
            found.prompt(file, line(match), match.group(1), match.group(2)[1:-1].strip())
    for match in _JS_MESSAGE.finditer(text):
        if not any(p["name"] == match.group(2) for p in found.prompts):  # a variable that is listed already
            found.prompt(file, line(match), "system message", match.group(1)[1:-1].strip() if match.group(1) else None,
                         match.group(2) or "")
    for match in _JS_ARGUMENT.finditer(text):
        if len(match.group(2)) > MIN_PROMPT:
            found.prompt(file, line(match), match.group(1), match.group(2)[1:-1].strip())
    for match in _JS_SETTING.finditer(text):
        name, value = _JS_NAMES.get(match.group(1), match.group(1)), match.group(2)
        value = value[1:-1] if value[0] in "\"'`" else float(value) if "." in value else int(value)
        found.setting(name, value, file, line(match))
        if name in _LENGTH_SETTINGS:
            found.seen.add("max_tokens")
    routes = list(_JS_ROUTE.finditer(text))
    for number, match in enumerate(routes):
        body = text[match.end():routes[number + 1].start() if number + 1 < len(routes) else match.end() + 4000]
        inputs = re.findall(r"req\.body\.([A-Za-z_]\w{0,40})", body)
        for group in re.findall(r"\{([^{}\n]{0,200})\}\s{0,8}=\s{0,8}req\.body", body):
            inputs += re.findall(r"[A-Za-z_]\w{0,40}", group)
        outputs = re.findall(r"\.json\(\s{0,8}\{\s{0,8}([A-Za-z_]\w{0,40})", body)
        found.routes.append({"file": file, "line": line(match), "method": match.group(1).upper(), "path": match.group(2),
                             "inputs": dict.fromkeys(inputs, False), "outputs": list(dict.fromkeys(outputs)),
                             "login": bool(re.search(r"authorization|x-api-key|requireAuth|passport|verifyToken",
                                                     text[match.start():match.end() + 4000], re.I))})
    for match in re.finditer(r"""\bcors\(\s{0,8}\)|origin\s{0,8}:\s{0,8}["']\*["']|"""
                             r"""Access-Control-Allow-Origin["']?\s{0,8}[,:]\s{0,8}["']\*""", text):
        found.concerns.append(("CORS open to every site", file, line(match)))
    for host, service in _HOSTS.items():
        if host in text:
            found.services.setdefault(service, file)
            if service not in _NO_LANGUAGE_MODEL:
                found.seen.add("model call")
    if re.search(r"\.(create|generateContent|generateText|streamText)\(", text):
        found.seen.add("model call")
    if re.search(r"\btimeout\b|AbortSignal", text, re.I):
        found.seen.add("timeout")


# --- manifests and settings files --------------------------------------------

def manifest(file: str, text: str, found: Found) -> bool:
    """Libraries from a list of requirements. Read, never installed."""
    leaf = file.rsplit("/", 1)[-1].lower()
    if leaf.startswith("requirements") and leaf.endswith(".txt"):
        names = [re.match(r"\s*([A-Za-z0-9_.-]*)", line).group(1) for line in text.splitlines()]
    elif leaf == "pyproject.toml":
        data = tomllib.loads(text)
        listed = data.get("project", {}).get("dependencies", [])
        names = [re.match(r"\s*([A-Za-z0-9_.-]*)", str(entry)).group(1) for entry in listed]
        names += list(data.get("tool", {}).get("poetry", {}).get("dependencies", {}))
    elif leaf == "package.json":
        data = json.loads(text)
        names = [*data.get("dependencies", {}), *data.get("devDependencies", {})]
    else:
        return False
    for name in filter(None, names):
        name = name.lower().replace("_", "-")
        if name in LIBRARIES:
            found.libraries.append((name, file))
            if LIBRARIES[name]:
                found.services.setdefault(LIBRARIES[name], file)
    return True


def config_file(file: str, text: str, found: Found) -> None:
    """Prompts, model settings and tools in YAML or JSON."""
    data = json.loads(text) if file.lower().endswith(".json") else yaml.load(text, Loader=yaml.SafeLoader)
    waiting, done = [data], set()
    while waiting and len(done) < MAX_NODES:
        node = waiting.pop()
        if not isinstance(node, (dict, list)) or id(node) in done:  # an alias of YAML, seen before
            continue
        done.add(id(node))
        if isinstance(node, list):
            waiting += node[:MAX_NODES]
        if not isinstance(node, dict):
            continue
        waiting += list(node.values())[:MAX_NODES]
        for key, value in node.items():
            word = str(key).lower()
            if word in ("system", "system_prompt", "systemprompt", "instructions") and isinstance(value, str) \
                    and len(value.strip()) >= MIN_PROMPT:
                line = text.count("\n", 0, max(text.find(value.strip()[:30]), 0)) + 1
                found.prompt(file, line, str(key), value.strip())
            if word in SETTINGS:
                found.setting(word, value, file, text.count("\n", 0, max(text.find(str(key)), 0)) + 1)
        if node.get("role") in ("system", "developer") and isinstance(node.get("content"), str):
            found.prompt(file, 1, "system message", node["content"].strip())
        name = node.get("name")
        if isinstance(name, str) and any(k in node for k in ("parameters", "input_schema", "inputSchema")):
            line = text.count("\n", 0, max(text.find(name), 0)) + 1
            # Not the whole definition: written out, aliases could make it huge.
            shape = node.get("parameters") or node.get("input_schema") or node.get("inputSchema")
            fields = shape.get("properties") if isinstance(shape, dict) else None
            description = node.get("description") if isinstance(node.get("description"), str) else ""
            found.tools.append({"name": name, "file": file, "line": line,
                                "words": f"{description} {' '.join(map(str, list(fields or {})[:100]))}"})
