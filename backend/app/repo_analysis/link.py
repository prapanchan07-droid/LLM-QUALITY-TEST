"""The link to a repository. Only GitHub links of a fixed form are accepted, and
every address that the platform calls is built from their parts: the text that a
user types is never requested."""

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

MAX_LINK = 2000
MAX_PARTS = 40  # of the branch and folder together
FORM = "give a link such as https://github.com/owner/repo, or https://github.com/owner/repo/tree/branch/folder"

_OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")


class RepoError(Exception):
    """A problem with the link or the repository, in words that are safe to show."""


class Unreachable(RepoError):
    """GitHub did not answer as it should. Not the fault of the link."""


class TooSlow(RepoError):
    """The analysis ran out of its time."""

    def __init__(self):
        super().__init__("reading the repository took too long")


class RateLimited(RepoError):
    """GitHub's limit of requests without a token is used up."""

    def __init__(self, message: str, retry_at: float | None):
        super().__init__(message)
        self.retry_at = retry_at  # seconds since 1970, if GitHub said when


@dataclass(frozen=True)
class Link:
    owner: str
    repo: str
    tree: tuple[str, ...] = ()  # what follows /tree/: the branch, then the folder


def odd_part(part: str) -> bool:
    """Whether this cannot be one name of a path."""
    return part in ("", ".", "..") or "/" in part or "\\" in part or any(ord(c) < 32 or ord(c) == 127 for c in part)


def parse_link(url: str) -> Link:
    url = url.strip()
    if len(url) > MAX_LINK or any(ord(c) <= 32 or ord(c) == 127 or c in "\\?#" for c in url):
        raise RepoError(FORM)
    try:
        found = urlsplit(url)
    except ValueError:
        raise RepoError(FORM) from None
    # The whole of netloc: no user name, no port and no other host.
    if found.scheme != "https" or found.netloc.lower() != "github.com":
        raise RepoError(FORM)
    parts = found.path.removesuffix("/").split("/")[1:]
    if len(parts) < 2 or (len(parts) > 2 and (parts[2] != "tree" or len(parts) < 4)):
        raise RepoError(FORM)
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not _OWNER.fullmatch(owner) or not _REPO.fullmatch(repo) or repo in (".", ".."):
        raise RepoError(FORM)
    try:
        tree = tuple(unquote(part, errors="strict") for part in parts[3:])
    except UnicodeDecodeError:
        raise RepoError(FORM) from None
    if len(tree) > MAX_PARTS or any(map(odd_part, tree)):
        raise RepoError(FORM)
    return Link(owner, repo, tree)
