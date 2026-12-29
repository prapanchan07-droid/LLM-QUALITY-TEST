"""What the checks got wrong on a real repository (T61), on made-up files.

As in test_repo_checks.py, no assert here has a secret in its expression.
"""

import json

import pytest

from app.repo_analysis import Snapshot
from app.repo_analysis.analyse import analyse
from fake_secrets import FAKE, shown


def report(files: dict) -> dict:
    return analyse(Snapshot(files={p: t.encode() for p, t in files.items()}, in_folder=len(files)))


def text_of(found: dict) -> str:
    return json.dumps(found, ensure_ascii=False) + repr(found)


def concerns(found: dict) -> list[str]:
    return [c["check"] for c in found["concerns"] if c["check"].startswith("no login")]


# --- names under which something is kept ---

@pytest.mark.parametrize("line", [
    'const chatStorageKey = "shop.chatHistory";',
    'const STORAGE_KEY = "shop:draft:v2";',
    'const cartCacheKey = "shop.cart_items";',
    'export const sessionKey = "helpdesk.lastVisit";',
])
def test_the_name_of_a_storage_place_is_not_a_secret(line):
    assert report({"web/app.ts": line})["secrets"] == []


@pytest.mark.parametrize("line", [
    'const chatStorageKey = "{}";',  # a random value under such a name
    'const SESSION_SECRET_KEY = "{}";',
    'const cacheApiKey = "{}";',
])
def test_a_random_value_under_such_a_name_is_reported(line):
    found = report({"web/app.ts": line.format(FAKE["generic"])})
    assert [s["kind"] for s in found["secrets"]] == ["possible secret"]
    leaked = shown(text_of(found))
    assert not leaked


@pytest.mark.parametrize("line", [
    'SESSION_SECRET_KEY = "shop.ordersHelpdesk"',  # the name speaks of a secret
    'cookie_signing_key = "shop.ordersHelpdesk"',
    'storage_account_key = "shop.ordersHelpdesk"',
    'session_key = "Correct-horse-battery"',  # words, but not a dotted name
])
def test_words_are_still_reported_under_a_name_that_guards_something(line):
    assert [s["kind"] for s in report({"app.py": line})["secrets"]] == ["possible secret"]


def test_a_known_key_form_is_found_under_a_storage_name():
    found = report({"web/app.ts": f'const chatStorageKey = "{FAKE["openai"]}";'})
    assert [s["kind"] for s in found["secrets"]] == ["OpenAI API key"]
    leaked = shown(text_of(found))
    assert not leaked


# --- values in test files ---

def test_a_secret_in_a_test_file_is_reported_labelled_and_listed_last():
    found = report({
        "tests/test_db.py": f'API_KEY = "{FAKE["generic"]}"\n',
        "zz/settings.py": f'API_KEY = "{FAKE["generic"]}"\n',
        "web/app.spec.ts": f'const k = "{FAKE["groq"]}";\n',
    })
    listed = [(s["kind"], s["file"], s["test_file"]) for s in found["secrets"]]
    assert listed[0] == ("possible secret", "zz/settings.py", False)
    assert sorted(listed[1:]) == [("Groq API key, in a test file", "web/app.spec.ts", True),
                                  ("possible secret, in a test file", "tests/test_db.py", True)]
    leaked = shown(text_of(found))
    assert not leaked


# --- prefixes of routers ---

ROUTERS = {
    "svc/app/main.py": (
        "from fastapi import FastAPI\n"
        "from app.api import talk\n"
        "from app.api.voice import router as voice_router\n"
        "app = FastAPI()\n"
        'app.include_router(talk.router, prefix="/api")\n'
        "app.include_router(voice_router)\n"
    ),
    "svc/app/api/talk.py": (
        "from fastapi import APIRouter\n"
        "from pydantic import BaseModel\n"
        'router = APIRouter(prefix="/chat")\n'
        "class Ask(BaseModel):\n"
        "    message: str\n"
        '@router.post("")\n'
        "def ask(body: Ask): pass\n"
    ),
    "svc/app/api/voice.py": (
        "from fastapi import APIRouter\n"
        "from . import notes\n"
        'router = APIRouter(prefix="/voice")\n'
        'router.include_router(notes.router, prefix="/v2")\n'
        '@router.websocket("/live")\n'
        "async def live(socket): pass\n"
    ),
    "svc/app/api/notes.py": (
        "from fastapi import APIRouter\n"
        'router = APIRouter(prefix="/notes")\n'
        '@router.delete("/{note_id}")\n'
        "def remove(note_id): pass\n"
    ),
}


def test_paths_carry_the_prefixes_of_their_routers():
    found = report(ROUTERS)
    assert [(r["method"], r["path"]) for r in found["routes"]] == [("POST", "/api/chat")]
    assert sorted(concerns(found)) == [
        "no login on the chat route: not found",
        "no login on the route DELETE /voice/v2/notes/{note_id}: not found",
        "no login on the route WEBSOCKET /voice/live: not found"]


def test_a_flask_blueprint_prefix():
    found = report({"web.py": (
        "from flask import Blueprint, Flask\n"
        'shop = Blueprint("shop", __name__, url_prefix="/shop")\n'
        "app = Flask(__name__)\n"
        "app.register_blueprint(shop)\n"
        '@shop.route("/buy", methods=["POST"])\n'
        "def buy(): pass\n"
    )})
    assert concerns(found) == ["no login on the route POST /shop/buy: not found"]


def test_routers_that_include_each_other_end():
    found = report({"loop.py": (
        "from fastapi import APIRouter\n"
        'a = APIRouter(prefix="/a")\n'
        'b = APIRouter(prefix="/b")\n'
        "a.include_router(b)\n"
        "b.include_router(a)\n"
        '@a.post("/x")\n'
        "def x(): pass\n"
    )})
    assert len(concerns(found)) == 1 and concerns(found)[0].endswith("/a/x: not found")


# --- routes without login ---

def test_an_upload_without_login_is_reported():
    found = report({"main.py": (
        "from fastapi import FastAPI, UploadFile\napp = FastAPI()\n"
        '@app.post("/speech/transcriptions")\n'
        "def transcribe(audio: UploadFile): pass\n"
    )})
    assert concerns(found) == ["no login on the route POST /speech/transcriptions: not found"]


@pytest.mark.parametrize("router", [
    'router = APIRouter(prefix="/files", dependencies=[Depends(current_user)])\napp.include_router(router)\n',
    'router = APIRouter(prefix="/files")\napp.include_router(router, dependencies=[Depends(require_login)])\n',
])
def test_a_route_behind_a_login_is_not_reported(router):
    found = report({"main.py": (
        "from fastapi import APIRouter, Depends, FastAPI, UploadFile\n"
        "app = FastAPI()\n" + router +
        '@router.post("/upload")\n'
        "def upload(file: UploadFile): pass\n"
    )})
    assert concerns(found) == []


@pytest.mark.parametrize("path", ["/auth/login", "/signup", "/webhooks/pay", "/password/reset"])
def test_a_route_that_has_to_be_open_is_not_reported(path):
    found = report({"main.py": (
        "from fastapi import FastAPI\napp = FastAPI()\n"
        f'@app.post("{path}")\n'
        "def open_route(): pass\n"
    )})
    assert concerns(found) == []


def test_reading_routes_are_not_reported():
    found = report({"main.py": (
        "from fastapi import FastAPI\napp = FastAPI()\n"
        '@app.get("/items")\n'
        "def items(): pass\n"
    )})
    assert concerns(found) == []


# --- speech and search services ---

@pytest.mark.parametrize("host, name", [
    ("api.elevenlabs.io", "ElevenLabs"), ("api.sarvam.ai", "Sarvam"), ("google.serper.dev", "Serper"),
])
@pytest.mark.parametrize("path, template", [
    ("speech.py", 'URL = "https://{}/v1/run"\n'), ("web/speech.ts", "const url = 'https://{}/v1/run';\n"),
])
def test_speech_and_search_services_are_listed(host, name, path, template):
    found = report({path: template.format(host)})
    assert [s["name"] for s in found["services"]] == [name]


@pytest.mark.parametrize("library, name", [("elevenlabs", "ElevenLabs"), ("sarvamai", "Sarvam")])
def test_their_libraries_are_recognised(library, name):
    found = report({"requirements.txt": library + "==1.0\n"})
    assert [lib["name"] for lib in found["libraries"]] == [library]


@pytest.mark.parametrize("host, asked", [
    ("api.elevenlabs.io", False), ("google.serper.dev", False), ("api.sarvam.ai", True),
])
def test_only_a_language_model_is_asked_for_a_limit_on_its_answer(host, asked):
    found = report({"web/talk.ts": f"const url = 'https://{host}/v1/run';\n"})
    assert any("max_tokens" in c["check"] for c in found["concerns"]) == asked


# --- a prompt that is only put together when the code runs ---

def test_a_prompt_of_placeholders_only_has_no_length():
    found = report({"chat.py": (
        "def ask(rules, context):\n"
        '    system = f"{rules}\\n\\n{context}"\n'
        '    return send(messages=[{"role": "system", "content": system}])\n'
    )})
    assert [(p["characters"], p["built_in_code"]) for p in found["prompts"]] == [(None, True)]


def test_a_prompt_with_words_around_a_placeholder_keeps_its_length():
    found = report({"chat.py": 'def ask(name):\n    system = f"You help the customers of the shop called {name} with their orders."\n'
                               '    return send(system=system)\n'})
    assert [p["built_in_code"] for p in found["prompts"]] == [False]


# --- speech routes are not chat routes ---

@pytest.mark.parametrize("path", [
    "/speech",
    "/api/v1/speech",
    "/api/v1/tts",
    "/api/v1/text-to-speech",
    "/api/v1/audio/speech",
    "/api/v1/voice/synthesize",
])
def test_a_speech_route_taking_text_is_not_a_chat_route(path):
    found = report({"api/speech.py": (
        "from fastapi import FastAPI\n"
        "from pydantic import BaseModel\n"
        "app = FastAPI()\n"
        "class Speak(BaseModel):\n"
        "    text: str\n"
        f'@app.post("{path}")\n'
        "def speak(body: Speak): pass\n"
    )})
    assert found["routes"] == []
    assert concerns(found) == [f"no login on the route POST {path}: not found"]


def test_audio_speech_with_input_field_is_not_a_chat_route():
    found = report({"api/speech.py": (
        "from fastapi import FastAPI\n"
        "from pydantic import BaseModel\n"
        "app = FastAPI()\n"
        "class SpeechReq(BaseModel):\n"
        "    input: str\n"
        '@app.post("/v1/audio/speech")\n'
        "def speak(body: SpeechReq): pass\n"
    )})
    assert found["routes"] == []
    assert concerns(found) == ["no login on the route POST /v1/audio/speech: not found"]


@pytest.mark.parametrize("path, field", [
    ("/voice", "message"),
    ("/api/voice-assistant", "question"),
    ("/audio-bot", "prompt"),
    ("/synthesis/summarize", "query"),
])
def test_speech_named_routes_with_chat_fields_remain_chat_routes(path, field):
    found = report({"api/assistant.py": (
        "from fastapi import FastAPI\n"
        "from pydantic import BaseModel\n"
        "app = FastAPI()\n"
        "class Body(BaseModel):\n"
        f"    {field}: str\n"
        f'@app.post("{path}")\n'
        "def handle(body: Body): return {'reply': 'ok'}\n"
    )})
    assert [(r["method"], r["path"], r["body_field"]) for r in found["routes"]] == [
        ("POST", path, field)
    ]
    assert concerns(found) == ["no login on the chat route: not found"]


def test_speech_route_does_not_steal_chat_concerns_from_real_chat_route():
    # a_speech.py sorts before z_chat.py alphabetically.
    found = report({
        "api/a_speech.py": (
            "from fastapi import APIRouter\n"
            "from pydantic import BaseModel\n"
            'router = APIRouter(prefix="/api/v1")\n'
            "class SpeechBody(BaseModel):\n"
            "    text: str\n"
            '@router.post("/speech")\n'
            "def synthesize(body: SpeechBody): pass\n"
        ),
        "api/z_chat.py": (
            "from fastapi import APIRouter\n"
            "from pydantic import BaseModel\n"
            'router = APIRouter(prefix="/api/v1/chat")\n'
            "class ChatBody(BaseModel):\n"
            "    message: str\n"
            '@router.post("/messages")\n'
            "def send_message(body: ChatBody): return {'reply': 'hi'}\n"
        ),
        "main.py": (
            "from fastapi import FastAPI\n"
            "from api import a_speech, z_chat\n"
            "app = FastAPI()\n"
            "app.include_router(a_speech.router)\n"
            "app.include_router(z_chat.router)\n"
        ),
    })
    assert [(r["method"], r["path"], r["file"]) for r in found["routes"]] == [
        ("POST", "/api/v1/chat/messages", "api/z_chat.py")
    ]
    by_check = {c["check"]: c["file"] for c in found["concerns"]}
    assert by_check["no login on the chat route: not found"] == "api/z_chat.py"
    assert by_check["no login on the route POST /api/v1/speech: not found"] == "api/a_speech.py"
    assert by_check["no limit on the length of a message: not found"] == "api/z_chat.py"
    assert by_check["no limit on the number of requests: not found"] == "api/z_chat.py"
