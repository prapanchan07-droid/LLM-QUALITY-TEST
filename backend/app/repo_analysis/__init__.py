"""Reads a chatbot's public GitHub repository without running anything in it (T54).

docs/REPO_ANALYSIS.md has the design. `fetch` is the way in: it downloads one
commit as an archive and reads it in memory. Nothing is written to disk, run,
installed or imported, and no file content is logged.
"""

import time
from dataclasses import dataclass

import httpx

from app.repo_analysis.archive import Limits, Snapshot, read_archive
from app.repo_analysis.github import Commit, GitHub
from app.repo_analysis.link import Link, RateLimited, RepoError, TooSlow, Unreachable, parse_link

__all__ = ["Commit", "Fetched", "Limits", "Link", "RateLimited", "RepoError", "Snapshot", "TooSlow", "Unreachable",
           "fetch", "parse_link", "read_archive"]


@dataclass(frozen=True)
class Fetched:
    link: Link
    commit: Commit
    snapshot: Snapshot


def fetch(url: str, *, limits: Limits = Limits(), transport: httpx.BaseTransport | None = None,
          token: str | None = None) -> Fetched:
    """The files of the repository or folder that `url` names, at one commit.
    RepoError, with words that are safe to show, if that cannot be done. Blocks."""
    link = parse_link(url)
    ends = time.monotonic() + limits.seconds
    with GitHub(ends, transport, token) as github:
        commit = github.resolve(link)
        data = github.download(link, commit.sha, limits.download)
    return Fetched(link, commit, read_archive(data, commit.folder, commit.sha, limits, ends))
