"""Fixes from the review of sign-in, keys and addresses (T90)."""

import asyncio
import gzip
import importlib.util
import io
import struct
import time
import tracemalloc
import zipfile
from pathlib import Path

import httpx
import pytest

from app.adapters.connection_check import try_out
from app.adapters.http_chat import HttpChatAdapter, TooLarge, _read_capped
from app.adapters.settings import changed
from app.generator import documents, seed
from app.judge import contacts

KEY = "unit-test-key-1234567890"


def quickly(work, limit=5.0):
    """Each of these took from several seconds to hours before."""
    start = time.perf_counter()
    result = work()
    assert time.perf_counter() - start < limit
    return result


# --- long input must not hang the server

@pytest.mark.parametrize("text", ["1 " * 5000, "Rs 5 " * 4000], ids=["digits", "amounts"])
def test_a_long_list_of_numbers_is_read_quickly(text):
    quickly(lambda: contacts.read(text))


def test_phone_numbers_are_still_found():
    found = contacts.listed("Call 1800-123-4567 24 hours, or +91 98765 43210. Fee Rs 98765 43210.")
    assert found == ["1800-123-4567", "+91 98765 43210"]


@pytest.mark.parametrize("unit", ["[", "-", "[]("])
def test_a_document_of_one_repeated_mark_is_read_quickly(unit):
    quickly(lambda: documents._markdown(unit * 40_000))


def test_links_and_table_rules_are_still_read_the_same():
    blocks, _ = documents._markdown("See [the rules](https://college.example/rules) now.\n\n|---|:--|\n\nDone")
    assert blocks == ["See the rules now.", "Done"]


@pytest.mark.parametrize("text", ["a" * 40_000, "## Facts\nA: " + "-" * 40_000 + "x\n|" + "-" * 40_000 + "x"],
                         ids=["long word", "long rule"])
def test_a_seed_of_one_long_word_is_read_quickly(text):
    def read():
        try:
            seed.parse_seed(text)
        except seed.GeneratorError:
            pass

    quickly(read)


def test_a_table_that_would_grow_without_bound_is_refused():
    table = "|a|" + "L" * 10_000 + "|\n|---|---|\n" + "|x|y|\n" * 1500
    with pytest.raises(seed.GeneratorError, match="tables are too large"):
        quickly(lambda: seed.parse_seed(table))
    usual = "| Course | Fee |\n|---|---|\n| B.Tech | 120000 |\n"
    assert "B.Tech: Fee: 120000." in seed._rows_as_facts(usual)


# --- nothing is unpacked without a limit

def docx(size: int, method=zipfile.ZIP_DEFLATED, stated: int | None = None) -> bytes:
    """A Word file whose text is `size` zero bytes and claims to be `stated` long."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as archive:
        archive.writestr("word/document.xml", b"\0" * size)
    data = out.getvalue()
    if stated is not None:
        data = data.replace(struct.pack("<I", size), struct.pack("<I", stated))
    return data


def test_a_word_file_that_lies_about_its_size_is_not_unpacked_in_full():
    bomb = docx(200_000_000, stated=1000)
    tracemalloc.start()
    with pytest.raises(Exception):
        documents._docx(bomb)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 20_000_000


def test_a_word_file_packed_another_way_is_refused():
    with pytest.raises(documents.GeneratorError, match="not a Word document"):
        documents._docx(docx(1000, method=zipfile.ZIP_BZIP2))


def test_bytes_after_the_end_of_a_packed_reply_are_not_kept():
    async def pieces():
        yield gzip.compress(b"ok")
        for _ in range(200):
            yield b"x" * 65_536

    async def read():
        response = httpx.Response(200, headers={"content-encoding": "gzip"}, stream=Stream(pieces()))
        return await _read_capped(response)

    class Stream(httpx.AsyncByteStream):
        def __init__(self, source):
            self.source = source

        async def __aiter__(self):
            async for piece in self.source:
                yield piece

    tracemalloc.start()
    assert asyncio.run(read()).content == b"ok"
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 5_000_000


def adapter(answer) -> HttpChatAdapter:
    made = HttpChatAdapter("https://bot.example/chat", "BOT_TEST_KEY")
    made._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return made


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("BOT_TEST_KEY", KEY)


def test_json_that_is_nested_too_deeply_is_not_a_crash(key):
    text = '{"reply": "hi", "x": ' + "[" * 100_000 + "]" * 100_000 + "}"

    def answer(request):
        return httpx.Response(200, content=text.encode(), headers={"content-type": "application/json"})

    assert asyncio.run(try_out(adapter(answer), {"message": "Hi"}))["problem"] == "not_json"
    assert asyncio.run(adapter(answer).send({"message": "Hi"})).error == "reply field missing in response"


# --- keys

def test_a_key_across_the_cut_of_a_long_error_is_not_stored_in_part(key):
    def answer(request):
        return httpx.Response(400, text="a" * 9_990 + KEY + " more")

    reply = asyncio.run(adapter(answer).send({"message": "Hi"}))

    assert KEY[:8] not in reply.raw["body"] and len(reply.raw["body"]) == 10_000


@pytest.mark.parametrize("settings, named", [
    ({"body": {"q": "{{question}}", "api_key": "abc123def456"}}, "body.api_key"),
    ({"body": {"q": "{{question}}", "more": [{"clientSecret": "abc123def456"}]}}, "body.more.clientSecret"),
    ({"headers": {"X-AuthToken": "abc123def456"}}, "headers.X-AuthToken"),
    ({"headers": {"X-ClientSecret": "abc123def456"}}, "headers.X-ClientSecret"),
])
def test_a_secret_in_the_settings_is_refused(settings, named):
    with pytest.raises(ValueError, match=f"{named} looks like a secret") as refused:
        changed({}, settings)
    assert "abc123def456" not in str(refused.value)


def test_ordinary_settings_and_those_already_stored_still_work():
    body = {"q": "{{question}}", "max_tokens": 500, "max_token": "1000", "api_key": "<your key>",
            "cache_key": "my-cache-v1", "auth": "none", "user": "student-0001"}
    assert changed({}, {"body": body, "headers": {"X-Tenant": "acme-university"}})["body"] == body
    stored = {"headers": {"X-AuthToken": "kept-from-before1"}}
    assert changed(stored, {"timeout_s": 40})["headers"] == stored["headers"]


def test_the_agent_suite_script_never_prints_the_admin_key(monkeypatch, capsys, tmp_path):
    path = Path(__file__).resolve().parents[2] / "scripts" / "agent_suite.py"
    spec = importlib.util.spec_from_file_location("agent_suite_t90", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    pack = tmp_path / "pack.yaml"
    pack.write_text("name: x", encoding="utf-8")

    def broken(request):
        raise httpx.LocalProtocolError(f"Illegal header value b'Bearer {KEY}'")

    client = httpx.Client(transport=httpx.MockTransport(broken), base_url="http://127.0.0.1:1")
    assert script.main(["app", str(pack)], client=client) == 2
    assert KEY not in capsys.readouterr().err
