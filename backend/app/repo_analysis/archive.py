"""Reads a .tar.gz of a repository in memory, on the assumption that it is hostile.

Nothing is extracted: only the content of ordinary files is returned, as bytes.
Links, devices and sparse files are skipped. The size is counted while it is
unpacked, so a small archive cannot unpack into a huge one. An archive over one
of its own limits is refused as a whole; a file over a reading limit is skipped
and reported.
"""

import gzip
import io
import tarfile
import time
import zlib
from collections import Counter
from dataclasses import dataclass, field

from app.repo_analysis.github import TOO_SLOW
from app.repo_analysis.link import RepoError, odd_part


@dataclass(frozen=True)
class Limits:
    download: int = 20_000_000      # the archive as it is sent
    unpacked: int = 100_000_000     # and unpacked, the whole repository
    entries: int = 20_000           # of the archive
    folder_files: int = 5_000       # in the chosen folder
    files: int = 500                # that are read
    file: int = 1_000_000
    document: int = 5_000_000       # PDF and Word
    total: int = 20_000_000         # of all files that are read
    header: int = 16_000            # one long name or extended header of the archive
    seconds: float = 60.0


DAMAGED = "the archive is damaged or is not a .tar.gz file"
MAX_NAMED = 20  # paths named for each reason
MAX_PATH = 1000

LINK = "a link or special file"
ODD = "an unusual path"
TWICE = "the same path twice"
FOLDER = "in a folder that is not read"
LOCK = "a lock file"
BINARY = "not a text file"
LFS = "kept in Git LFS"
TOO_LARGE = "larger than the limit for one file"
TOO_MANY = "over the number of files that are read"
TOO_MUCH = "over the total size that is read"
# Reasons that mean that something which would have been read was left out.
CUT = (TOO_LARGE, TOO_MANY, TOO_MUCH)

_SKIPPED_FOLDERS = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build", "__pycache__", "site-packages"}
_LOCK_FILES = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml"}
_BINARY = set("png jpg jpeg gif webp ico bmp tif tiff psd mp3 mp4 wav ogg avi mov mkv webm zip gz tgz tar rar 7z bz2 "
              "xz jar war exe msi dll so dylib bin dat pkl pt pth ckpt safetensors gguf onnx h5 npy npz parquet "
              "feather db sqlite woff woff2 ttf eot otf pyc class o a lib whl egg doc xls xlsx ppt pptx".split())
# Read first, so that the limits cut documents before the code of the chatbot.
_CODE = set("py js jsx ts tsx mjs cjs json yaml yml toml ini cfg conf env".split())
_DOCUMENTS = set("md markdown txt rst pdf docx csv tsv".split())


@dataclass
class Snapshot:
    """What was read of one commit. Paths are relative to the chosen folder and
    come from the repository: escape them before they are shown."""
    # Not in repr: an error report must not print what a file holds.
    files: dict[str, bytes] = field(default_factory=dict, repr=False)
    in_folder: int = 0  # ordinary files there, read or not
    skipped: Counter = field(default_factory=Counter)
    examples: dict[str, list[str]] = field(default_factory=dict, repr=False)  # reason: some paths

    def skip(self, reason: str, path: str) -> None:
        self.skipped[reason] += 1
        named = self.examples.setdefault(reason, [])
        if len(named) < MAX_NAMED:
            named.append(path[:200].encode("utf-8", "replace").decode("utf-8"))

    @property
    def complete(self) -> bool:
        return not any(self.skipped[reason] for reason in CUT)


class _Unpacked:
    """The unpacked bytes of a gzip file, counted as they are read."""

    def __init__(self, data: bytes, most: int, ends: float):
        self._file = gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb")
        self._most, self._ends, self._count = most, ends, 0

    def read(self, size: int = -1) -> bytes:
        part = self._file.read(65536 if size < 0 else min(size, 65536))
        self._count += len(part)
        if self._count > self._most:
            raise RepoError(f"the repository is too large: more than {self._most:,} bytes unpacked")
        if time.monotonic() > self._ends:
            raise RepoError(TOO_SLOW)
        return part


def _member_type(header_limit: int) -> type[tarfile.TarInfo]:
    """TarInfo that refuses what tarfile would otherwise accept quietly."""
    extended = (tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE,
                tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK)

    class Member(tarfile.TarInfo):
        @classmethod
        def fromtarfile(cls, tar):
            try:
                return super().fromtarfile(tar)
            # After the first header, tarfile takes these for the end of the
            # archive: the rest would be missing without a word.
            except (tarfile.InvalidHeaderError, tarfile.TruncatedHeaderError, tarfile.EmptyHeaderError):
                raise RepoError(DAMAGED) from None

        def _proc_member(self, tar):
            if self.size < 0 or (self.type in extended and self.size > header_limit):
                raise RepoError("the archive has a header that is too large to be real")
            if self.type == tarfile.GNUTYPE_SPARSE:  # Git writes none, and reading one has no bound
                raise RepoError("the archive has a sparse file")
            return super()._proc_member(tar)

    return Member


def _members(data: bytes, limits: Limits, ends: float, sha: str | None):
    """(open tar file, member) for every entry, and the checks of the whole."""
    unpacked = _Unpacked(data, limits.unpacked, ends)
    with tarfile.open(fileobj=unpacked, mode="r|", tarinfo=_member_type(limits.header)) as tar:
        for count, member in enumerate(tar, 1):
            if count > limits.entries:
                raise RepoError(f"the repository has more than {limits.entries:,} files and folders")
            # Before tarfile skips over it: a size past the end would be read for ever.
            if member.size < 0:
                raise RepoError(DAMAGED)
            if member.size > limits.unpacked:
                raise RepoError(f"the repository is too large: more than {limits.unpacked:,} bytes unpacked")
            if len(tar.pax_headers) > 20:  # Git writes one; each is copied to every file
                raise RepoError(DAMAGED)
            # GitHub writes the commit into the archive.
            comment = tar.pax_headers.get("comment")
            if sha and comment and comment != sha:
                raise RepoError("the archive is not of the commit that was asked for")
            yield tar, member
        while unpacked.read(65536):  # to the end, where gzip checks that nothing is missing
            pass


def _extension(name: str) -> str:
    return name.rsplit(".", 1)[1].lower() if "." in name else ""


def _rank(path: str) -> tuple:
    name = path.rsplit("/", 1)[-1].lower()
    kind = _extension(name)
    if kind in _CODE or name.startswith((".env", "requirements")) or "prompt" in name:
        group = 0
    else:
        group = 1 if kind in _DOCUMENTS else 2
    return group, path.count("/"), path


def _list(data: bytes, folder: str, limits: Limits, ends: float, sha: str | None,
          found: Snapshot) -> dict[str, tuple[int, int]]:
    """First pass, names and sizes only: {path: (position in the archive, size)}
    of the files that could be read."""
    wanted = tuple(folder.split("/")) if folder else ()
    listed: dict[str, tuple[int, int]] = {}
    seen: set[str] = set()
    root = None
    for position, (_, member) in enumerate(_members(data, limits, ends, sha)):
        name = member.name
        parts = name.split("/")
        root = parts[0] if root is None else root
        if member.isdir():
            continue
        # Everything is in one folder, named after the repository and commit.
        if parts[0] != root or len(parts) < 2 or len(name) > MAX_PATH or any(map(odd_part, parts)) \
                or name.encode("utf-8", "ignore").decode("utf-8") != name:
            found.skip(ODD, name)
            continue
        parts = parts[1:]
        if tuple(parts[:len(wanted)]) != wanted or len(parts) == len(wanted):
            continue
        parts = parts[len(wanted):]
        path = "/".join(parts)
        if not member.isreg() or member.sparse is not None:
            found.skip(LINK, path)
            continue
        if path in seen:
            found.skip(TWICE, path)
            continue
        seen.add(path)
        found.in_folder += 1
        if found.in_folder > limits.folder_files:
            raise RepoError(f"more than {limits.folder_files:,} files: give a link to the folder of the chatbot, "
                            ".../tree/branch/folder")
        leaf, kind = parts[-1], _extension(parts[-1])
        if _SKIPPED_FOLDERS.intersection(parts[:-1]):
            found.skip(FOLDER, path)
        elif leaf.lower() in _LOCK_FILES or kind == "lock":
            found.skip(LOCK, path)
        elif kind in _BINARY:
            found.skip(BINARY, path)
        elif member.size > (limits.document if kind in ("pdf", "docx") else limits.file):
            found.skip(TOO_LARGE, path)
        else:
            listed[path] = (position, member.size)
    if root is None:
        raise RepoError("the repository is empty")
    if not found.in_folder:
        raise RepoError("there are no files in that folder" if folder else "there are no files to read")
    return listed


def _read(data: bytes, folder: str, sha: str | None, limits: Limits, ends: float) -> Snapshot:
    found = Snapshot()
    listed = _list(data, folder, limits, ends, sha, found)
    chosen: dict[int, str] = {}
    total = 0
    for path in sorted(listed, key=_rank):
        position, size = listed[path]
        if len(chosen) >= limits.files:
            found.skip(TOO_MANY, path)
        elif total + size > limits.total:
            found.skip(TOO_MUCH, path)
        else:
            chosen[position] = path
            total += size
    # Second pass: the chosen ones, in the order of the archive.
    for position, (tar, member) in enumerate(_members(data, limits, ends, sha)):
        path = chosen.get(position)
        if path is None:
            continue
        content = tar.extractfile(member).read()  # into memory, never to a file
        if content.startswith(b"version https://git-lfs.github.com/spec/"):
            found.skip(LFS, path)
        elif _extension(path) not in ("pdf", "docx") and b"\0" in content[:8192]:
            found.skip(BINARY, path)
        else:
            found.files[path] = content
    return found


def read_archive(data: bytes, folder: str = "", sha: str | None = None, limits: Limits = Limits(),
                 ends: float | None = None) -> Snapshot:
    """The files under `folder` in a .tar.gz from GitHub. RepoError if the archive
    cannot be trusted or is too large."""
    ends = time.monotonic() + limits.seconds if ends is None else ends
    try:
        return _read(data, folder, sha, limits, ends)
    except (tarfile.TarError, EOFError, OSError, zlib.error, ValueError, OverflowError, IndexError,
            RecursionError):  # a long chain of headers recurses
        raise RepoError(DAMAGED) from None
