"""The few calls to GitHub: which commit a link means, and its archive.

Only public repositories are read. Without a token that is 60 requests an hour for
the whole server; a token (QE_GITHUB_TOKEN) raises it to 5,000 and is sent to
api.github.com only. Only api.github.com and, for the archive, codeload.github.com
are called. Redirects are followed by hand, after their address was checked.
"""

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

import httpx

from app.repo_analysis.link import Link, RateLimited, RepoError, TooSlow, Unreachable

API = "https://api.github.com"
ARCHIVE_HOST = "codeload.github.com"
MAX_ANSWER = 5_000_000  # of one answer of the API
MAX_REDIRECTS = 3
MAX_PAGES = 10  # of the branches that start the same way
REQUEST_S = 15.0
NOT_PUBLIC = "there is no public repository at that link"
BAD_TOKEN = "the server's QE_GITHUB_TOKEN is not a GitHub token. Correct it, or remove it to go on without one"
REFUSED_TOKEN = ("GitHub refused the server's token (QE_GITHUB_TOKEN): it is wrong or has expired. "
                 "Replace it, or remove it to go on without one")
_SHA = re.compile(r"[0-9a-f]{40}")
# Nothing else may go into a header: an error about a bad header repeats its value.
_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,255}")


@dataclass(frozen=True)
class Commit:
    sha: str
    ref: str  # the branch, tag or commit that the link meant
    folder: str  # "" for the whole repository


def _host(url: str) -> str:
    """The host of an https address, or "" for anything else."""
    try:
        found = urlsplit(url)
    except ValueError:
        return ""
    return found.netloc.lower() if found.scheme == "https" else ""


class GitHub:
    def __init__(self, ends: float, transport: httpx.BaseTransport | None = None, token: str | None = None):
        token = (token or "").strip()
        if token and not _TOKEN.fullmatch(token):
            raise Unreachable(BAD_TOKEN)
        self._token = token  # never in a log, a message or a result
        self._ends = ends  # time.monotonic() at which everything must be done
        self._http = httpx.Client(transport=transport, follow_redirects=False, headers={
            "User-Agent": "qe-platform-repo-analysis", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Accept-Encoding": "identity"})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._http.close()

    def _left(self) -> float:
        left = self._ends - time.monotonic()
        if left <= 0:
            raise TooSlow()
        return left

    def _get(self, url: str, most: int) -> tuple[httpx.Response, bytes]:
        """One request. The body is read only up to `most`, whatever its header says."""
        body = bytearray()
        # Per request, so that no other address can ever get it.
        headers = {"Authorization": f"Bearer {self._token}"} if self._token and _host(url) == "api.github.com" else {}
        try:
            with self._http.stream("GET", url, headers=headers, timeout=min(REQUEST_S, self._left())) as response:
                if response.status_code == 200:
                    for part in response.iter_raw():
                        body += part
                        if len(body) > most:
                            raise RepoError(f"the repository is too large: more than {most:,} bytes to download")
                        self._left()
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise Unreachable(f"could not reach GitHub ({type(exc).__name__})") from None
        return response, bytes(body)

    def _check(self, response: httpx.Response) -> None:
        headers = response.headers
        if response.status_code == 401 and self._token and response.request.url.host == "api.github.com":
            raise Unreachable(REFUSED_TOKEN)
        if response.status_code in (403, 429) and (headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers):
            try:  # retry-after is what GitHub says for a short limit of its own
                retry_at = time.time() + int(headers["retry-after"]) if "retry-after" in headers \
                    else int(headers["x-ratelimit-reset"])
                again = f"after {datetime.fromtimestamp(retry_at, timezone.utc):%H:%M} UTC"
            except (KeyError, ValueError, OverflowError, OSError):
                retry_at, again = None, "in some minutes"
            limit = "for the server's token" if self._token else "of requests without a token"
            raise RateLimited(f"GitHub's limit {limit} is used up. Try again {again}", retry_at)
        if response.status_code == 409:  # what GitHub says of an empty repository
            raise RepoError("the repository has no commit yet")
        if response.status_code != 200:
            kind = Unreachable if response.status_code >= 500 else RepoError
            raise kind(f"GitHub answered HTTP {response.status_code}")

    def _api(self, url: str, missing: str | None):
        """The JSON of an API address, or None for a 404 when `missing` is None."""
        for _ in range(MAX_REDIRECTS + 1):
            response, body = self._get(url, MAX_ANSWER)
            if response.status_code in (301, 302, 307):  # a repository that was renamed
                url = response.headers.get("location", "")
                if _host(url) != "api.github.com":
                    raise RepoError("GitHub redirected to an address that is not followed")
                continue
            if response.status_code == 404:
                if missing is None:
                    return None, response
                raise RepoError(missing)
            self._check(response)
            try:
                return json.loads(body), response
            except ValueError:
                raise RepoError("GitHub's answer could not be read") from None
        raise RepoError("GitHub redirected too often")

    def _commit_of(self, base: str, ref: str) -> str:
        data, _ = self._api(f"{base}/commits/{quote(ref, safe='/')}", "there is no such commit in the repository")
        return _sha(data)

    def _refs(self, base: str, kind: str, first: str) -> list[dict]:
        """The branches or tags whose names start with `first`."""
        url, found = f"{base}/git/matching-refs/{kind}/{quote(first, safe='')}", []
        for _ in range(MAX_PAGES):
            data, response = self._api(url, None)
            found += data if isinstance(data, list) else []
            url = response.links.get("next", {}).get("url", "")
            if _host(url) != "api.github.com":
                break
        return found

    def resolve(self, link: Link) -> Commit:
        base = f"{API}/repos/{link.owner}/{link.repo}"
        about, _ = self._api(base, NOT_PUBLIC)
        # With a token GitHub also shows private repositories: only one that is
        # said to be public goes on. "internal" is not public either.
        if not isinstance(about, dict) or about.get("private") is not False \
                or about.get("visibility", "public") != "public":
            raise RepoError(NOT_PUBLIC)
        tree = link.tree
        if not tree:
            branch = str(about.get("default_branch") or "")
            data, _ = self._api(f"{base}/git/ref/heads/{quote(branch, safe='/')}", "the repository has no commit")
            return Commit(_sha((data or {}).get("object")), branch, "")
        if _SHA.fullmatch(tree[0]):
            return Commit(self._commit_of(base, tree[0]), tree[0], "/".join(tree[1:]))
        # The branch may hold slashes. Git allows no branch `a` next to `a/b`,
        # so at most one branch name matches the start of the path.
        for kind in ("heads", "tags"):
            for ref in self._refs(base, kind, tree[0]):
                name = str(ref.get("ref", "")).removeprefix(f"refs/{kind}/")
                parts = tuple(name.split("/"))
                if tree[:len(parts)] != parts:
                    continue
                target = ref.get("object") or {}
                # An annotated tag is its own object, which names the commit.
                sha = _sha(target) if target.get("type") == "commit" else self._commit_of(base, f"{kind}/{name}")
                return Commit(sha, name, "/".join(tree[len(parts):]))
        raise RepoError("there is no branch, tag or commit at that link")

    def download(self, link: Link, sha: str, most: int) -> bytes:
        """The .tar.gz of one commit, at most `most` bytes."""
        url = f"{API}/repos/{link.owner}/{link.repo}/tarball/{sha}"
        for _ in range(MAX_REDIRECTS + 1):
            response, _body = self._get(url, MAX_ANSWER)
            address = response.headers.get("location", "")
            if response.status_code not in (301, 302, 307) or _host(address) != "api.github.com":
                break
            url = address  # a repository that was renamed
        if response.status_code != 302:
            self._check(response)
            raise RepoError("GitHub did not give the archive")
        if _host(address) != ARCHIVE_HOST:
            raise RepoError("GitHub redirected to an address that is not followed")
        response, body = self._get(address, most)
        self._check(response)
        return body


def _sha(data) -> str:
    sha = str(data.get("sha", "")) if isinstance(data, dict) else ""
    if not _SHA.fullmatch(sha):
        raise RepoError("GitHub's answer could not be read")
    return sha
