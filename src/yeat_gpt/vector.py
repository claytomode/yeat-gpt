"""Local TF-IDF vector store over catalog lines. No hosted embedding API."""

from __future__ import annotations

import math
import re
from collections import Counter

from yeat_gpt.lyrics import load_songs, song_lines

_TOKEN = re.compile(r"[a-z0-9ëüöïä']{3,}")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.casefold())


class LyricVectors:
    """In-memory vector index. Built from the catalog on first use."""

    def __init__(self, songs: list[dict] | None = None) -> None:
        self.songs = songs if songs is not None else load_songs()
        self.docs: list[dict] = []
        self.idf: dict[str, float] = {}
        self.vectors: list[dict[str, float]] = []
        self.term_freqs: list[Counter] = []
        self.doc_len: list[int] = []
        self.avg_len = 1.0
        self._build()

    def _build(self) -> None:
        raw: list[Counter] = []
        df: Counter = Counter()
        for song in self.songs:
            lines = song_lines(song)
            for index, line in enumerate(lines):
                tokens = tokenize(line)
                if len(tokens) < 2:
                    continue
                counts = Counter(tokens)
                raw.append(counts)
                self.term_freqs.append(counts)
                self.doc_len.append(sum(counts.values()))
                df.update(counts.keys())
                self.docs.append(
                    {
                        "title": str(song.get("title") or ""),
                        "line": line,
                        "index": index,
                        "lines": lines,
                    }
                )
        n_docs = max(len(raw), 1)
        self.idf = {
            term: math.log((1 + n_docs) / (1 + freq)) + 1.0 for term, freq in df.items()
        }
        self.vectors = [self._weight(counts) for counts in raw]
        if self.doc_len:
            self.avg_len = sum(self.doc_len) / len(self.doc_len)

    def _weight(self, counts: Counter) -> dict[str, float]:
        if not counts:
            return {}
        total = sum(counts.values())
        vec = {
            term: (freq / total) * self.idf.get(term, 0.0) for term, freq in counts.items()
        }
        norm = math.sqrt(sum(value * value for value in vec.values())) or 1.0
        return {term: value / norm for term, value in vec.items()}

    def search(self, query: str, *, limit: int = 5) -> list[dict]:
        terms = tokenize(query)
        if not terms or not self.docs:
            return []
        qset = set(terms)
        scored: list[tuple[int, int, float, int]] = []
        k1 = 1.5
        b = 0.75
        rarest = max(qset, key=lambda term: self.idf.get(term, 0.0))
        for index, counts in enumerate(self.term_freqs):
            matched = sum(1 for term in qset if counts.get(term))
            if not matched:
                continue
            score = 0.0
            doc_len = self.doc_len[index]
            for term in qset:
                freq = counts.get(term, 0)
                if not freq:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = freq + k1 * (1 - b + b * doc_len / self.avg_len)
                score += idf * (freq * (k1 + 1)) / denom
            rare = 1 if counts.get(rarest) else 0
            scored.append((rare, matched, score, index))
        scored.sort(reverse=True)
        hits = []
        for _rare, _matched, score, index in scored[:limit]:
            doc = self.docs[index]
            hits.append(
                {
                    "score": round(score, 4),
                    "title": doc["title"],
                    "line": doc["line"],
                    "index": doc["index"],
                    "lines": doc["lines"],
                }
            )
        return hits

    def lines_about(self, query: str, *, width: int = 3) -> str | None:
        hits = self.search(query, limit=1)
        if not hits:
            return None
        hit = hits[0]
        lines = hit["lines"]
        start = max(0, int(hit["index"]) - 0)
        chunk = lines[start : start + width]
        if len(chunk) < 2 and start > 0:
            chunk = lines[start - 1 : start + width]
        return "\n".join(chunk) if chunk else None


_INDEX: LyricVectors | None = None


def lyric_index(songs: list[dict] | None = None) -> LyricVectors:
    global _INDEX
    if songs is not None:
        return LyricVectors(songs)
    if _INDEX is None:
        _INDEX = LyricVectors()
    return _INDEX
