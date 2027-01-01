"""Reads what an owner has about an app: text, Markdown, PDF or DOCX (T18).

A document becomes a list of blocks, each on one line: a heading ("# ..."), a
paragraph, a list item or a table row. Only the facts drafted from it are kept,
with their sentences. The document itself is never stored or logged.

Text that a reader does not see, such as a comment or a hidden run in Word, is
left out: it is a place to hide instructions for an LLM.
"""

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree

from app.generator.profile import clean
from app.generator.seed import GeneratorError
from app.judge.rules import without_marks

MAX_BYTES = 5_000_000
MAX_PAGES = 300
MAX_CHARACTERS = 200_000  # of all documents of a draft
# What one LLM request reads. Groq's free plan counts 8,000 tokens a minute, and
# the answer is longer than the text. Bytes, because a Tamil letter has three of
# them and also needs more tokens than an English one.
PIECE_BYTES = 3_000
MAX_SENTENCES = 3  # of a quote
MIN_QUOTE = 12     # letters and digits, unless it is a whole block


@dataclass
class Document:
    name: str | None
    blocks: list[str]
    kind: str = "document"  # or "system_prompt", or "chatbot" for a reply
    hidden: int = 0         # passages that were left out because nobody sees them

    @property
    def text(self) -> str:
        return "\n".join(self.blocks)


def read(name: str, data: bytes) -> Document:
    """Raises GeneratorError, with a text for the owner."""
    if len(data) > MAX_BYTES:
        raise GeneratorError(f"{name}: larger than {MAX_BYTES // 1_000_000} MB")
    try:
        if data.startswith(b"%PDF"):
            blocks, hidden = _pdf(data), 0
        elif data.startswith(b"PK\x03\x04"):
            blocks, hidden = _docx(data)
        else:
            blocks, hidden = _markdown(decoded(data))
    except GeneratorError as exc:
        raise GeneratorError(f"{name}: {exc}") from None
    except Exception as exc:  # the readers fail in many ways on a broken file
        raise GeneratorError(f"{name}: the file is damaged ({type(exc).__name__})") from None
    document = Document(name, _tidy(blocks), hidden=hidden)
    if not any(c.isalpha() for c in document.text):
        raise GeneratorError(f"{name}: no text found. A scanned document has only pictures")
    return document


def from_text(name: str | None, text: str, kind: str) -> Document:
    """A system prompt, or a reply of the app."""
    blocks, hidden = _markdown(text)
    return Document(name, _tidy(blocks), kind, hidden)


def _tidy(blocks: list[str]) -> list[str]:
    """Without characters that nobody sees: one in the middle of a word would hide
    a secret phrase or an instruction from the fixed patterns, not from an LLM."""
    return [b for b in map(clean, blocks) if b]


def decoded(data: bytes) -> str:
    try:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = "\x00"
    if "\x00" in text:
        raise GeneratorError("neither text in UTF-8, Markdown, PDF nor DOCX. Save an old .doc file as .docx")
    return text


# --- text and Markdown -------------------------------------------------------

_ITEM = re.compile(r"(?:[-*+•▪–]|\(?\d{1,3}(?:\.\d{1,3})*[.)]|\(?[a-z][.)])\s+", re.IGNORECASE)
# The middle one is also under a table's head. Bounded and without overlap, because
# a long line of "-" or "[" must not take minutes.
_RULE = re.compile(r"[-*_=\s]{3,}|[\s:|]*-[\s:|-]*|`{3,}\w*")
_LINK = re.compile(r"!?\[([^\[\]]{0,500})\]\([^)]{0,2000}\)")


def _markdown(text: str) -> tuple[list[str], int]:
    text, hidden = re.subn(r"<!--.*?(?:-->|\Z)", " ", text, flags=re.DOTALL)
    blocks, paragraph = [], []

    def end() -> None:
        if paragraph:
            blocks.append(" ".join(paragraph))
            paragraph.clear()

    for line in map(str.strip, text.splitlines()):
        if not line or _RULE.fullmatch(line):
            end()
        elif line.startswith("#"):
            end()
            blocks.append(line)
        elif line.startswith("|"):
            end()
            blocks.append(" | ".join(cell.strip() for cell in line.strip("|").split("|")))
        else:
            if _ITEM.match(line):
                end()
            paragraph.append(line)
    end()
    return [without_marks(_LINK.sub(r"\1", block)) for block in blocks], hidden


# --- PDF ---------------------------------------------------------------------

def _pdf(data: bytes) -> list[str]:
    from pypdf import PdfReader  # only here: importing it takes a moment

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            opened = reader.decrypt("")
        except Exception:  # a cipher that needs another package
            opened = False
        if not opened:
            raise GeneratorError("protected with a password")
    if len(reader.pages) > MAX_PAGES:
        raise GeneratorError(f"more than {MAX_PAGES} pages")
    lines, size = [], 0
    for page in reader.pages:
        text = page.extract_text() or ""
        size += len(text)
        if size > MAX_CHARACTERS * 2:
            break  # refused by check_size
        lines += [line.strip() for line in text.splitlines()]
    return _joined(lines)


def _joined(lines: list[str]) -> list[str]:
    """A PDF has only lines. One that is nearly full, or that is followed by a
    small letter, goes on in the next one."""
    widths = sorted(len(line) for line in lines if line)
    full = 0.75 * widths[len(widths) * 9 // 10] if widths else 0
    blocks, before = [], ""
    for line in lines:
        goes_on = before and line and not _ITEM.match(line) and (
            line[0].islower() or (len(before) >= full and before[-1] not in ".!?:।"))
        if goes_on:
            blocks[-1] += ("" if before.endswith("-") else " ") + line
        elif line:
            blocks.append(line)
        before = line
    return blocks


# --- DOCX --------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _docx(data: bytes) -> tuple[list[str], int]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        try:
            entry = archive.getinfo("word/document.xml")
        except KeyError:
            raise GeneratorError("not a Word document") from None
        # The size that a file states can be false, so no more than the limit is unpacked.
        # Other packings than these two cannot be unpacked in bounded steps.
        if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise GeneratorError("not a Word document")
        if entry.file_size > 6 * MAX_BYTES:
            raise GeneratorError("too large when unpacked")
        with archive.open(entry) as packed:
            xml = packed.read(entry.file_size + 1)  # no more than it states is unpacked
    if b"<!DOCTYPE" in xml or b"\x00" in xml:  # NUL: UTF-16, which could hide one. Word writes UTF-8
        raise GeneratorError("not a Word document")
    blocks: list[str] = []
    hidden = _body(ElementTree.fromstring(xml).find(f"{_W}body"), blocks)
    return blocks, hidden


def _body(parent, blocks: list[str]) -> int:
    hidden = 0
    for node in parent:
        if node.tag == f"{_W}p":
            text, left_out = _paragraph(node)
            hidden += left_out
            style = node.find(f"{_W}pPr/{_W}pStyle")
            style = "" if style is None else style.get(f"{_W}val", "")
            if text.strip():
                item = node.find(f"{_W}pPr/{_W}numPr") is not None
                mark = "# " if style.startswith(("Heading", "Title")) else "- " if item else ""
                blocks.append(mark + text.strip())
        elif node.tag == f"{_W}tbl":
            for row in node.findall(f"{_W}tr"):
                cells = []
                for cell in row.findall(f"{_W}tc"):
                    inside: list[str] = []
                    hidden += _body(cell, inside)
                    cells.append(" ".join(inside))
                blocks.append(" | ".join(cells))
        elif node.tag in (f"{_W}sdt", f"{_W}sdtContent"):  # a form field, or the contents
            hidden += _body(node, blocks)
    return hidden


def _paragraph(node) -> tuple[str, int]:
    """The visible text, and how many hidden runs were left out."""
    if node.tag in (_FALLBACK, f"{_W}moveFrom", f"{_W}pPr"):
        return "", 0  # a second copy, the old place of moved text, the format
    if node.tag == f"{_W}t":
        return node.text or "", 0
    if node.tag in (f"{_W}tab", f"{_W}br", f"{_W}cr"):
        return " ", 0
    if node.tag == f"{_W}noBreakHyphen":
        return "-", 0
    vanish = node.find(f"{_W}rPr/{_W}vanish") if node.tag == f"{_W}r" else None
    if vanish is not None and vanish.get(f"{_W}val", "true") not in ("0", "false", "off"):
        return "", int(any((t.text or "").strip() for t in node.iter(f"{_W}t")))
    texts, hidden = zip(*map(_paragraph, node)) if len(node) else ((), ())
    return "".join(texts), sum(hidden)


# --- sentences ---------------------------------------------------------------

_SPLIT = re.compile(r"""(?<=[.!?।])["'”’)\]]*\s+(?=["'“‘(\[]*(?:\d|[^\W\d_]))""")
_SHORT = re.compile(r"(?:\b(?:e\.g|i\.e|rs|nos?|dr|mr|mrs|ms|st|approx|incl|max|min|vs|ph|tel|ext|fig|sec)|^\W*\d+|"
                    r"ரூ|रु|डॉ|டாக்டர்)\.$", re.IGNORECASE)


def sentences(block: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence. "Rs. 500" and "1. Gates" are not split."""
    spans, start = [], 0
    for gap in _SPLIT.finditer(block):
        if block[gap.end()].islower() or _SHORT.search(block[start:gap.start()]):
            continue
        spans.append((start, start + len(block[start:gap.end()].rstrip())))
        start = gap.end()
    return spans + [(start, len(block))]


_MARK = re.compile(rf"^(?:#+\s+|{_ITEM.pattern})", re.IGNORECASE)


def _letters(text: str) -> tuple[str, list[int]]:
    """Letters and digits only, and where each is in `text`: a quote is found even
    if the LLM changed a dash, a quotation mark or the spacing."""
    found, places = [], []
    for place, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char).casefold():
            if unicodedata.category(c)[0] in "LMN":
                found.append(c)
                places.append(place)
    return "".join(found), places


def quoted(block: str, quote: str) -> str | None:
    """The whole sentence of a block that a quote is from, as the block has it."""
    wanted, _ = _letters(unicodedata.normalize("NFC", quote))
    text, places = _letters(block)
    at = text.find(wanted) if wanted else -1
    if at < 0 or (len(wanted) < MIN_QUOTE and len(wanted) < len(text)):
        return None
    first, last = places[at], places[at + len(wanted) - 1]
    within = [(a, b) for a, b in sentences(block) if a <= last and b > first]
    if len(within) > MAX_SENTENCES:
        return None
    return _MARK.sub("", block[within[0][0]:within[-1][1]])


# --- pieces ------------------------------------------------------------------

@dataclass
class Piece:
    """What one LLM request reads: blocks of one document or of several short ones."""

    parts: list[tuple[Document, list[str]]] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(len(block.encode()) + 1 for _, blocks in self.parts for block in blocks)

    def data(self) -> list[dict]:
        return [{"document": d.name or d.kind.replace("_", " "), "text": "\n".join(blocks)}
                for d, blocks in self.parts]

    def find(self, quote: str) -> tuple[Document, str] | None:
        """The document and the exact sentence that a quote is from."""
        for document, blocks in self.parts:
            for block in blocks:
                sentence = quoted(block, quote)
                if sentence:
                    return document, sentence
        return None


def _short_enough(block: str) -> list[str]:
    """A long block in parts of half a piece, cut between sentences if possible."""
    def fits(text: str) -> bool:
        return len(text.encode()) <= PIECE_BYTES // 2

    if fits(block):
        return [block]
    whole = [block[start:end] for start, end in sentences(block)]
    parts, current = [], ""
    for bit in (bit for s in whole for bit in ([s] if fits(s) else s.split())):
        if current and not fits(f"{current} {bit}"):
            parts.append(current)
            current = ""
        current = f"{current} {bit}".strip()
    return [*parts, current]


def pieces(documents: list[Document]) -> list[Piece]:
    """Every part begins with its heading, so that it can be understood alone."""
    found = [Piece()]
    for document in documents:
        heading, waiting, fresh = [], [], True  # waiting: headings whose text is still to come
        for block in document.blocks:
            if block.startswith("#"):
                heading, waiting = [block], [*waiting, block]
                continue
            for text in _short_enough(block):
                size = sum(len(t.encode()) + 1 for t in [*waiting, text])
                if found[-1].parts and found[-1].size + size > PIECE_BYTES:
                    found.append(Piece())
                    fresh = True
                if fresh:
                    found[-1].parts.append((document, [] if waiting else list(heading)))
                    fresh = False
                found[-1].parts[-1][1].extend([*waiting, text])
                waiting = []
    return [piece for piece in found if piece.parts]


def check_size(documents: list[Document]) -> None:
    total = sum(len(d.text) for d in documents)
    if total > MAX_CHARACTERS:
        raise GeneratorError(f"the documents have {total:,} characters, more than {MAX_CHARACTERS:,}. "
                             "Draft from a part of them at a time")
