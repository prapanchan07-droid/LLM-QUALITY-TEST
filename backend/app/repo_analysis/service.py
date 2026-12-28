"""One whole analysis: read the repository a link names and check it (T56).

The time limit of the design, 60 seconds, is for the two together. Nothing is
stored or logged here.
"""

import time

import httpx

from app.repo_analysis import Limits, fetch
from app.repo_analysis.analyse import analyse
from app.repo_analysis.masking import mask


def analyse_link(url: str, *, limits: Limits = Limits(), transport: httpx.BaseTransport | None = None,
                 token: str | None = None, keep: dict | None = None) -> dict:
    """The findings for the repository or folder at `url`. RepoError, with words
    that are safe to show, if there are none."""
    started = time.monotonic()
    fetched = fetch(url, limits=limits, transport=transport, token=token)
    found = analyse(fetched.snapshot, seconds=limits.seconds - (time.monotonic() - started), keep=keep)
    link, commit, snapshot = fetched.link, fetched.commit, fetched.snapshot
    return {
        "repository": {"owner": link.owner, "repo": link.repo, "ref": mask(commit.ref, set()),
                       "commit": commit.sha, "folder": mask(commit.folder, set())},
        "files": {"in_folder": snapshot.in_folder, "read": len(snapshot.files)},
        **found,
    }
