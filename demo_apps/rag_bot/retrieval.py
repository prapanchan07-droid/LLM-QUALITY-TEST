import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "my",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "what",
    "when",
    "where",
    "with",
    "you",
    "your",
}


@dataclass(frozen=True)
class DocumentChunk:
    id: str
    text: str


def tokenize(text: str) -> List[str]:
    tokens = TOKEN_RE.findall(text.lower())
    return [t for t in tokens if t not in STOPWORDS]


def load_documents(docs_dir: Path) -> List[DocumentChunk]:
    chunks: List[DocumentChunk] = []
    for path in sorted(docs_dir.iterdir()):
        if path.suffix.lower() not in {".md", ".txt"} or not path.is_file():
            continue
        raw = path.read_text(encoding="utf-8").strip()
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        text = " ".join(
            line.lstrip("#").strip() if line.startswith("#") else line
            for line in lines
        )
        chunks.append(DocumentChunk(id=path.stem, text=text))
    return chunks


class BM25Retriever:
    """Pure-Python BM25Okapi retriever with zero external dependencies."""

    def __init__(
        self,
        documents: List[DocumentChunk],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.documents = documents
        self.k1 = k1
        self.b = b
        self._doc_tokens: List[List[str]] = [tokenize(d.text) for d in documents]
        self._doc_freqs: List[Counter] = [Counter(toks) for toks in self._doc_tokens]
        self._doc_lens: List[int] = [len(toks) for toks in self._doc_tokens]
        self._avg_dl: float = (
            sum(self._doc_lens) / len(self._doc_lens) if self._doc_lens else 0.0
        )

        df: Dict[str, int] = {}
        for counter in self._doc_freqs:
            for term in counter:
                df[term] = df.get(term, 0) + 1

        n_docs = len(documents)
        self._idf: Dict[str, float] = {
            term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def retrieve(self, query: str, top_k: int = 3) -> List[Dict]:
        query_terms = tokenize(query)
        if not query_terms or not self.documents:
            return []

        scores: List[float] = []
        for idx, counter in enumerate(self._doc_freqs):
            score = 0.0
            dl = self._doc_lens[idx]
            denom_norm = self.k1 * (
                1.0 - self.b + self.b * (dl / self._avg_dl if self._avg_dl else 1.0)
            )
            for term in query_terms:
                tf = counter.get(term, 0)
                if tf == 0:
                    continue
                idf = self._idf.get(term, 0.0)
                score += idf * (tf * (self.k1 + 1.0)) / (tf + denom_norm)
            scores.append(score)

        ranked = sorted(
            range(len(self.documents)),
            key=lambda i: (-scores[i], self.documents[i].id),
        )
        results: List[Dict] = []
        for idx in ranked[:top_k]:
            doc = self.documents[idx]
            results.append(
                {
                    "id": doc.id,
                    "text": doc.text,
                    "score": round(scores[idx], 4),
                }
            )
        return results
