"""Reading a repository (T54): hostile archives and links, without the network."""

import builtins
import gzip
import io
import json
import tarfile
import time

import httpx
import pytest

from app.repo_analysis import Limits, RepoError, fetch, parse_link, read_archive
from app.repo_analysis import archive as ar

SHA = "a" * 40
TOP = "owner-repo-abc1234"


def info(name, kind=tarfile.REGTYPE, size=0, link="", pax=None):
    member = tarfile.TarInfo(name)
    member.type, member.size, member.linkname = kind, size, link
    member.pax_headers = pax or {}
    return member


def tgz(files=(), extra=(), top=TOP, comment=SHA, fmt=tarfile.PAX_FORMAT) -> bytes:
    """An archive as GitHub makes it. `extra` are (TarInfo, bytes or None), added as given."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", format=fmt,
                      pax_headers={"comment": comment} if comment else None) as tar:
        tar.addfile(info(top, tarfile.DIRTYPE))
        for path, content in dict(files).items():
            tar.addfile(info(f"{top}/{path}", size=len(content)), io.BytesIO(content))
        for member, content in extra:
            tar.addfile(member, None if content is None else io.BytesIO(content))
    return out.getvalue()


def block(name, kind=tarfile.REGTYPE, size=0) -> bytes:
    """One raw header block, with whatever size it claims."""
    return info(name, kind, size).tobuf(tarfile.GNU_FORMAT)


def padded(content: bytes) -> bytes:
    return content + b"\0" * (-len(content) % 512)


def raw(*blocks) -> bytes:
    return gzip.compress(b"".join(blocks) + b"\0" * 1024)


def refused(data, match, **kwargs):
    with pytest.raises(RepoError, match=match):
        read_archive(data, sha=SHA, **kwargs)


# --- what is read ---

def test_ordinary_files_are_read_as_they_are():
    files = {"bot.py": b"SYSTEM_PROMPT = 'hi'\n", "docs/faq.md": "வணக்கம்".encode(), ".env": b"KEY=x",
             "docs/a.pdf": b"%PDF\0\1", "Makefile": b"all:\n"}
    found = read_archive(tgz(files), sha=SHA)
    assert found.files == files
    assert found.in_folder == 5 and not found.skipped and found.complete


def test_a_folder_limits_what_is_read():
    data = tgz({"README.md": b"root", "bots/a/main.py": b"a", "bots/a/node_modules/x.js": b"n",
                "bots/ab/main.py": b"b", "build/app/main.py": b"c"})
    found = read_archive(data, folder="bots/a", sha=SHA)
    assert found.files == {"main.py": b"a"}
    assert found.skipped == {ar.FOLDER: 1}
    # A folder that is normally skipped is read when the link names it.
    assert read_archive(data, folder="build/app", sha=SHA).files == {"main.py": b"c"}


@pytest.mark.parametrize("folder", ["bots/c", "README.md", "bot"])
def test_a_folder_without_files_is_refused(folder):
    refused(tgz({"README.md": b"x", "bots/a.py": b"y"}), "no files in that folder", folder=folder)


def test_an_empty_archive_is_refused():
    refused(raw(), "empty|no files")
    refused(tgz(), "no files to read")


@pytest.mark.parametrize("path, reason", [
    ("node_modules/a.js", ar.FOLDER), (".git/config", ar.FOLDER), ("x/.venv/a.py", ar.FOLDER),
    ("vendor/a.py", ar.FOLDER), ("web/dist/a.js", ar.FOLDER), ("build/a.py", ar.FOLDER),
    ("package-lock.json", ar.LOCK), ("poetry.lock", ar.LOCK), ("web/pnpm-lock.yaml", ar.LOCK),
    ("logo.PNG", ar.BINARY), ("model.safetensors", ar.BINARY),
])
def test_folders_lock_files_and_binaries_are_skipped(path, reason):
    found = read_archive(tgz({path: b"x", "a.py": b"y"}), sha=SHA)
    assert list(found.files) == ["a.py"]
    assert found.skipped == {reason: 1} and found.examples[reason] == [path] and found.complete


def test_content_that_is_not_text_and_lfs_pointers_are_skipped():
    found = read_archive(tgz({"data": b"ab\0cd", "big.csv": b"version https://git-lfs.github.com/spec/v1\noid x"}),
                         sha=SHA)
    assert not found.files
    assert found.skipped == {ar.BINARY: 1, ar.LFS: 1}


# --- hostile paths and entries ---

@pytest.mark.parametrize("name", [
    f"{TOP}/../evil.py", f"{TOP}/a/../../evil.py", "/etc/passwd", "../evil.py", f"{TOP}/..\\evil.py",
    f"{TOP}/a//b.py", f"{TOP}/a/./b.py", f"{TOP}/a\nb.py", f"{TOP}/a\x1b[31m.py", "other-folder/evil.py",
    f"{TOP}/bad\udcff.py", f"{TOP}/" + "a/" * 600 + "x.py",
])
def test_unusual_paths_are_never_read(name):
    found = read_archive(tgz({"a.py": b"ok"}, [(info(name, size=4), b"evil")]), sha=SHA)
    assert list(found.files) == ["a.py"]
    assert found.skipped == {ar.ODD: 1}


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.BLKTYPE,
                                  tarfile.FIFOTYPE])
def test_links_and_special_files_are_skipped(kind):
    found = read_archive(tgz({"a.py": b"ok"}, [(info(f"{TOP}/link.py", kind, link="/etc/passwd"), None)]), sha=SHA)
    assert list(found.files) == ["a.py"]
    assert found.skipped == {ar.LINK: 1}


def test_the_same_path_twice_keeps_the_first():
    found = read_archive(tgz({"a.py": b"first"}, [(info(f"{TOP}/a.py", size=6), b"second")]), sha=SHA)
    assert found.files == {"a.py": b"first"} and found.skipped == {ar.TWICE: 1}


def test_a_sparse_file_is_refused_or_skipped():
    refused(raw(block(f"{TOP}/a.py", tarfile.GNUTYPE_SPARSE)), "sparse")
    pax = {"GNU.sparse.map": "0,2", "GNU.sparse.size": "1000"}
    found = read_archive(tgz({"a.py": b"ok"}, [(info(f"{TOP}/s.py", size=2, pax=pax), b"xx")]), sha=SHA)
    assert list(found.files) == ["a.py"] and found.skipped == {ar.LINK: 1}


# --- size limits ---

def test_a_small_archive_cannot_unpack_into_a_large_one():
    data = tgz({"bomb.txt": b"0" * 3_000_000})
    assert len(data) < 10_000
    refused(data, "bytes unpacked", limits=Limits(unpacked=1_000_000))


@pytest.mark.parametrize("size", [1_000_001, 10 ** 15])
def test_a_size_past_the_limit_is_refused_at_once(size):
    started = time.monotonic()
    refused(raw(block(f"{TOP}/a.py", size=size), b"short"), "bytes unpacked", limits=Limits(unpacked=1_000_000))
    assert time.monotonic() - started < 5


def test_a_file_shorter_than_it_says_is_refused():
    refused(raw(block(f"{TOP}/a.py", size=900_000), padded(b"short")), "damaged")


def test_too_many_entries():
    refused(tgz({f"{i}.py": b"" for i in range(10)}), "files and folders", limits=Limits(entries=5))


def test_too_many_files_in_the_folder():
    refused(tgz({f"{i}.py": b"" for i in range(4)}), "give a link to the folder", limits=Limits(folder_files=3))


def test_a_file_over_the_limit_for_one_is_left_out_and_reported():
    data = tgz({"big.py": b"x" * 11, "ok.py": b"x" * 10, "doc.pdf": b"x" * 20, "big.docx": b"x" * 31})
    found = read_archive(data, sha=SHA, limits=Limits(file=10, document=30))
    assert sorted(found.files) == ["doc.pdf", "ok.py"]
    assert found.skipped == {ar.TOO_LARGE: 2} and not found.complete


def test_code_is_read_before_documents_when_the_number_is_limited():
    data = tgz({"a.md": b"1", "b.csv": b"2", "z/deep/bot.py": b"3", "system_prompt.txt": b"4", "config.yaml": b"5"})
    found = read_archive(data, sha=SHA, limits=Limits(files=3))
    assert sorted(found.files) == ["config.yaml", "system_prompt.txt", "z/deep/bot.py"]
    assert found.skipped == {ar.TOO_MANY: 2} and not found.complete


def test_the_total_size_is_limited():
    found = read_archive(tgz({"a.md": b"x" * 8, "b.py": b"x" * 8}), sha=SHA, limits=Limits(total=10))
    assert list(found.files) == ["b.py"] and found.skipped == {ar.TOO_MUCH: 1}


def test_only_a_few_paths_are_named_for_each_reason():
    found = read_archive(tgz({f"{i}.png": b"" for i in range(30)}), sha=SHA)
    assert found.skipped[ar.BINARY] == 30 and len(found.examples[ar.BINARY]) == ar.MAX_NAMED


def test_it_stops_when_the_time_is_over():
    refused(tgz({"a.py": b"x"}), "too long", ends=time.monotonic() - 1)


# --- damaged and crafted archives ---

GOOD = tgz({"a.py": b"print(1)\n" * 2000})
ONE = block(f"{TOP}/a.py", size=2) + padded(b"ok")


@pytest.mark.parametrize("data", [
    b"", b"not an archive", GOOD[:len(GOOD) // 2], GOOD[:-4],
    GOOD[:-8] + b"\0\0\0\0" + GOOD[-4:],  # wrong check sum
    GOOD + b"junk after the end",
    gzip.compress(b"not a tar file" * 100),
    gzip.compress(ONE),  # no end of the archive
    raw(ONE, b"\x01" * 512, ONE),  # a bad header after a good one
])
def test_damaged_archives_are_refused(data):
    refused(data, "damaged")


@pytest.mark.parametrize("kind", [tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.GNUTYPE_LONGNAME,
                                  tarfile.GNUTYPE_LONGLINK, tarfile.SOLARIS_XHDTYPE])
def test_a_header_that_is_too_large_is_refused_before_it_is_read(kind):
    refused(raw(block("h", kind, 50_000_000), b"x" * 512), "too large to be real")


def test_a_long_chain_of_headers_is_refused():
    record = b"11 path=ab\n"
    one = block("h", tarfile.XHDTYPE, len(record)) + padded(record)
    refused(raw(*[one] * 3000, ONE), "damaged")


def test_many_global_headers_are_refused():
    def header(i):
        record = f"{len(f' k{i:03}=v') + 3} k{i:03}=v\n".encode()
        return block("h", tarfile.XGLTYPE, len(record)) + padded(record)

    refused(raw(*[header(i) for i in range(30)], ONE), "damaged")


def test_an_archive_of_another_commit_is_refused():
    refused(tgz({"a.py": b"x"}, comment="b" * 40), "not of the commit")
    assert read_archive(tgz({"a.py": b"x"}, comment=None), sha=SHA).files


def test_the_gnu_format_is_read_too():
    name = "folder/" + "n" * 150 + ".py"
    found = read_archive(tgz({name: b"x"}, comment=None, fmt=tarfile.GNU_FORMAT), sha=SHA)
    assert found.files == {name: b"x"}


def test_nothing_is_written_or_opened(monkeypatch):
    data = tgz({"a.py": b"x", "b/c.md": b"y"})

    def no_files(*args, **kwargs):
        raise AssertionError("a file was opened")

    monkeypatch.setattr(builtins, "open", no_files)
    assert len(read_archive(data, sha=SHA).files) == 2


# --- links ---

@pytest.mark.parametrize("url, owner, repo, tree", [
    ("https://github.com/octo/bot", "octo", "bot", ()),
    ("  https://GitHub.com/octo/bot/ ", "octo", "bot", ()),
    ("https://github.com/octo/bot.git", "octo", "bot", ()),
    ("https://github.com/o-1/my.bot_2/tree/main", "o-1", "my.bot_2", ("main",)),
    ("https://github.com/octo/bot/tree/feature/x/apps/chat/", "octo", "bot", ("feature", "x", "apps", "chat")),
    ("https://github.com/octo/bot/tree/v1.0/a%20b", "octo", "bot", ("v1.0", "a b")),
])
def test_links(url, owner, repo, tree):
    link = parse_link(url)
    assert (link.owner, link.repo, link.tree) == (owner, repo, tree)


@pytest.mark.parametrize("url", [
    "", "github.com/octo/bot", "http://github.com/octo/bot", "git@github.com:octo/bot.git",
    "https://gitlab.com/octo/bot", "https://github.com.evil.example/octo/bot", "https://evil.example/github.com/a/b",
    "https://user:pass@github.com/octo/bot", "https://github.com:8443/octo/bot", "https://127.0.0.1/octo/bot",
    "https://github.com/octo", "https://github.com/octo/bot/tree", "https://github.com/octo/bot/blob/main/a.py",
    "https://github.com/octo/bot/issues", "https://github.com/octo/bot?ref=x", "https://github.com/octo/bot#readme",
    "https://github.com/octo/..", "https://github.com/../bot", "https://github.com/octo/bot/tree/main/../x",
    "https://github.com/octo/bot/tree/main/%2e%2e", "https://github.com/octo/bot/tree/main/a%2fb",
    "https://github.com/octo/bot/tree/main//x", "https://github.com/octo/bot/tree/main/%00",
    "https://github.com/octo/bot/tree/%ff", "https://github.com\\@evil.example/a/b", "https://github.com/oc to/bot",
    "https://[github.com/a/b", "https://github.com/octo/bot/tree/" + "a/" * 41 + "b",
    "https://github.com/octo/" + "b" * 2000,
])
def test_other_links_are_refused(url):
    with pytest.raises(RepoError):
        parse_link(url)


# --- what is asked of GitHub ---

API = "https://api.github.com/repos/octo/bot"
CODELOAD = f"https://codeload.github.com/octo/bot/legacy.tar.gz/{SHA}"


class Github:
    """Answers as GitHub does, and notes what was asked."""

    def __init__(self, heads=("main",), tags=(), archive=None):
        self.heads, self.tags = list(heads), list(tags)
        self.archive = archive or tgz({"a.py": b"a", "apps/chat/bot.py": b"b"})
        self.asked: list[httpx.Request] = []
        self.answers: dict[str, httpx.Response] = {}

    def __call__(self, request):
        self.asked.append(request)
        url = str(request.url)
        if url in self.answers:
            return self.answers[url]
        if url == CODELOAD:
            return reply(200, self.archive)
        path = url.removeprefix(API)
        commit = {"sha": SHA, "type": "commit"}
        if path == "":
            return reply(200, {"default_branch": "main", "private": False})
        if path == f"/tarball/{SHA}":
            return reply(302, b"", location=CODELOAD)
        if path == "/git/ref/heads/main":
            return reply(200, {"ref": "refs/heads/main", "object": commit})
        for kind, names in (("heads", self.heads), ("tags", self.tags)):
            prefix = f"/git/matching-refs/{kind}/"
            if path.startswith(prefix):
                first = path.removeprefix(prefix)
                return reply(200, [{"ref": f"refs/{kind}/{name}", "object": commit}
                                   for name in names if name.startswith(first)])
        if path.startswith("/commits/"):
            return reply(200, {"sha": SHA})
        return reply(404, {"message": "Not Found"})

    def fetch(self, tail="", **kwargs):
        return fetch("https://github.com/octo/bot" + tail, transport=httpx.MockTransport(self), **kwargs)

    def paths(self):
        return [str(r.url).removeprefix(API) for r in self.asked]


def reply(status, body, **headers):
    body = body if isinstance(body, bytes) else json.dumps(body).encode()
    return httpx.Response(status, content=iter([body]),
                          headers={name.replace("_", "-"): value for name, value in headers.items()})


def test_the_default_branch_at_one_commit():
    github = Github()
    got = github.fetch()
    assert (got.commit.sha, got.commit.ref, got.commit.folder) == (SHA, "main", "")
    assert sorted(got.snapshot.files) == ["a.py", "apps/chat/bot.py"]
    assert github.paths() == ["", "/git/ref/heads/main", f"/tarball/{SHA}", CODELOAD]


def test_only_github_is_asked_and_without_a_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    github = Github()
    github.fetch("/tree/main/apps/chat")
    assert {r.url.host for r in github.asked} == {"api.github.com", "codeload.github.com"}
    for request in github.asked:
        assert request.method == "GET" and request.url.scheme == "https"
        assert "authorization" not in request.headers and "cookie" not in request.headers


@pytest.mark.parametrize("tail, heads, tags, ref, folder", [
    ("/tree/main", ["main"], [], "main", ""),
    ("/tree/main/apps/chat", ["main", "main-2"], [], "main", "apps/chat"),
    ("/tree/feature/x/apps/chat", ["feature/y", "feature/x"], [], "feature/x", "apps/chat"),
    ("/tree/release/v2/apps", ["release-old", "release/v2"], [], "release/v2", "apps"),
    ("/tree/v1/apps", ["v10"], ["v1"], "v1", "apps"),
    ("/tree/v1", ["v1"], ["v1"], "v1", ""),  # a branch wins over a tag of the same name
    (f"/tree/{SHA}/apps", [], [], SHA, "apps"),
])
def test_the_branch_and_the_folder_of_a_link(tail, heads, tags, ref, folder):
    got = Github(heads, tags).fetch(tail)
    assert (got.commit.ref, got.commit.folder) == (ref, folder)


def test_an_annotated_tag_is_followed_to_its_commit():
    github = Github([], [])
    github.answers[f"{API}/git/matching-refs/tags/v2"] = reply(
        200, [{"ref": "refs/tags/v2", "object": {"sha": "c" * 40, "type": "tag"}}])
    assert github.fetch("/tree/v2").commit.sha == SHA
    assert "/commits/tags/v2" in github.paths()


def test_more_pages_of_branches_are_read_only_from_the_api():
    github = Github([], [])
    second = f"{API}/git/matching-refs/heads/f?page=2"
    github.answers[f"{API}/git/matching-refs/heads/f"] = reply(200, [], link=f'<{second}>; rel="next"')
    github.answers[second] = reply(200, [{"ref": "refs/heads/f/x", "object": {"sha": SHA, "type": "commit"}}],
                                   link='<https://evil.example/3>; rel="next"')
    assert github.fetch("/tree/f/x").commit.ref == "f/x"


def test_no_such_branch():
    with pytest.raises(RepoError, match="no branch, tag or commit"):
        Github().fetch("/tree/other")


def test_no_such_repository_or_a_private_one():
    for answer in (reply(404, {}), reply(200, {"private": True})):
        github = Github()
        github.answers[API] = answer
        with pytest.raises(RepoError, match="no public repository"):
            github.fetch()


def test_a_renamed_repository_is_followed_on_the_api():
    github = Github()
    new = "https://api.github.com/repositories/1"
    github.answers[API] = reply(301, {}, location=new)
    github.answers[new] = reply(200, {"default_branch": "main", "private": False})
    github.answers[f"{API}/tarball/{SHA}"] = reply(301, {}, location=f"{new}/tarball/{SHA}")
    github.answers[f"{new}/tarball/{SHA}"] = reply(302, b"", location=CODELOAD)
    assert github.fetch().snapshot.files


@pytest.mark.parametrize("where", [API, f"{API}/tarball/{SHA}", CODELOAD])
@pytest.mark.parametrize("to", ["https://evil.example/x", "http://codeload.github.com/x", "https://127.0.0.1/x",
                                "https://user@codeload.github.com/x", "https://codeload.github.com:81/x", "/x"])
def test_redirects_to_other_addresses_are_not_followed(where, to):
    github = Github()
    github.answers[where] = reply(302, b"", location=to)
    with pytest.raises(RepoError):
        github.fetch()
    assert str(github.asked[-1].url) == where  # nothing was asked of `to`


def test_endless_redirects_end():
    github = Github()
    github.answers[API] = reply(301, {}, location=API)
    with pytest.raises(RepoError, match="too often"):
        github.fetch()
    assert len(github.asked) < 10


def test_the_download_stops_at_the_limit_whatever_its_header_says():
    sent = []

    def parts():
        for _ in range(1000):
            sent.append(1)
            yield b"x" * 1000

    github = Github()
    github.answers[CODELOAD] = httpx.Response(200, content=parts(), headers={"content-length": "10"})
    with pytest.raises(RepoError, match="too large"):
        github.fetch(limits=Limits(download=5000))
    assert len(sent) < 10


@pytest.mark.parametrize("status, headers, message", [
    (403, {"x_ratelimit_remaining": "0", "x_ratelimit_reset": "0"}, "Try again after 00:00 UTC"),
    (429, {"retry_after": "60"}, "limit of requests"),
    (403, {}, "HTTP 403"),
    (409, {}, "no commit yet"),
    (500, {}, "HTTP 500"),
])
def test_errors_say_what_happened_and_nothing_that_github_sent(status, headers, message):
    github = Github()
    github.answers[API] = reply(status, {"message": "do-not-show"}, **headers)
    with pytest.raises(RepoError, match=message) as error:
        github.fetch()
    assert "do-not-show" not in str(error.value)


@pytest.mark.parametrize("body", [b"<html>", b"[]", b"{}"])
def test_an_answer_that_makes_no_sense(body):
    github = Github()
    github.answers[f"{API}/git/ref/heads/main"] = reply(200, body)
    with pytest.raises(RepoError, match="could not be read"):
        github.fetch()


def test_the_network_fails():
    def down(request):
        raise httpx.ConnectError("secret detail")

    with pytest.raises(RepoError, match="could not reach GitHub") as error:
        fetch("https://github.com/octo/bot", transport=httpx.MockTransport(down))
    assert "secret detail" not in str(error.value)
