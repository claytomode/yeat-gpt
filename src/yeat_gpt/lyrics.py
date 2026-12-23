"""Catalog lookup for bar requests. Chat stays chat; bars come from real lines."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from yeat_gpt.config import CATALOG_PATH
from yeat_gpt.eval_score import user_asked_for_bars


def load_songs(catalog_path: Path | None = None) -> list[dict]:
    path = catalog_path or CATALOG_PATH
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [song for song in payload if isinstance(song, dict)]


def song_lines(song: dict) -> list[str]:
    return [line.strip() for line in str(song.get("text") or "").splitlines() if line.strip()]


def _tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9ëüöïä']{3,}", text.casefold())}


def pick_song(query: str, songs: list[dict], rng: random.Random | None = None) -> dict | None:
    usable = [song for song in songs if len(song_lines(song)) >= 2]
    if not usable:
        return None
    rng = rng or random.Random()
    q_tokens = _tokens(query)
    titled = []
    query_fold = query.casefold()
    for song in usable:
        title = str(song.get("title") or "").strip()
        if title and title.casefold() in query_fold:
            titled.append(song)
    if titled:
        return rng.choice(titled)
    scored: list[tuple[int, dict]] = []
    for song in usable:
        blob = f"{song.get('title') or ''} {song.get('text') or ''}"
        overlap = len(q_tokens & _tokens(blob))
        scored.append((overlap, song))
    scored.sort(key=lambda item: item[0], reverse=True)
    best = scored[0][0]
    pool = [song for score, song in scored if score == best] if best else usable
    return rng.choice(pool)


def consecutive_chunk(lines: list[str], rng: random.Random) -> list[str]:
    count = rng.randint(2, min(4, len(lines)))
    start = rng.randint(0, len(lines) - count)
    return lines[start : start + count]


def lookup_bars(
    query: str,
    *,
    catalog_path: Path | None = None,
    songs: list[dict] | None = None,
    seed: int | None = None,
) -> str | None:
    """Return 2-4 real consecutive lines for a bar request, or None if no catalog."""
    catalog = songs if songs is not None else load_songs(catalog_path)
    topic = _topic_query(query)
    if topic:
        from yeat_gpt.vector import lyric_index

        found = lyric_index(catalog).lines_about(topic)
        if found:
            return found
    rng = random.Random(seed if seed is not None else query)
    song = pick_song(query, catalog, rng)
    if not song:
        return None
    chunk = consecutive_chunk(song_lines(song), rng)
    if not chunk:
        return None
    return "\n".join(chunk)


_BAR_FILLER = re.compile(
    r"\b(give|me|a|an|some|please|can|you|spit|write|drop|short|few|"
    r"bar|bars|verse|lyrics|rap|lines|line|about)\b",
    re.IGNORECASE,
)


def _topic_query(query: str) -> str:
    cleaned = _BAR_FILLER.sub(" ", query)
    return " ".join(cleaned.split())


def search_lyrics(
    query: str,
    *,
    catalog_path: Path | None = None,
    songs: list[dict] | None = None,
    limit: int = 5,
) -> list[dict]:
    """Direct lyric search: phrase hits first, then vector hits."""
    catalog = songs if songs is not None else load_songs(catalog_path)
    hits: list[dict] = []
    seen: set[str] = set()
    for score, title, line in rank_lyric_matches(query, catalog, limit=limit):
        seen.add(normalize_lyric(line))
        hits.append({"title": title, "line": line, "how": "direct", "score": round(score, 3)})
    from yeat_gpt.vector import lyric_index

    for hit in lyric_index(catalog).search(query, limit=limit):
        key = normalize_lyric(hit["line"])
        if key in seen:
            continue
        seen.add(key)
        hits.append(
            {
                "title": hit["title"],
                "line": hit["line"],
                "how": "vector",
                "score": hit["score"],
            }
        )
        if len(hits) >= limit:
            break
    return hits[:limit]


def maybe_bars_reply(user: str, **kwargs) -> str | None:
    if not user_asked_for_bars(user):
        return None
    return lookup_bars(user, **kwargs)


_FOLD_DECIDE = (
    ("couldn't", "cant"),
    ("couldnt", "cant"),
    ("can't", "cant"),
    ("cannot", "cant"),
)
_STOP = frozenset(
    "a i the to of and or on in my me you it is im i'm am do just".split()
)


def normalize_lyric(text: str) -> str:
    folded = text.casefold().replace("'", "").replace("'", "").replace("'", "")
    for src, dst in _FOLD_DECIDE:
        folded = folded.replace(src, dst)
    folded = re.sub(r"[^a-z0-9ë\s]", " ", folded)
    return " ".join(folded.split())


def _content_tokens(text: str) -> list[str]:
    return [tok for tok in normalize_lyric(text).split() if tok not in _STOP and len(tok) >= 3]


def _looks_like_question(text: str) -> bool:
    low = text.strip().casefold()
    if low.endswith("?"):
        return True
    return bool(
        re.match(
            r"^(what|why|how|who|where|when|can you|do you|are you|you good)\b",
            low,
        )
    )


_LEAD = ("yeah ", "uh ", "ayy ", "oh ", "ooh ")


def lyric_match_score(query: str, line: str) -> float:
    """Score how strongly a user string starts or quotes a catalog line."""
    q = normalize_lyric(query)
    n = normalize_lyric(line)
    if len(q) < 8 or len(q.split()) < 2 or not n:
        return 0.0
    core = n
    for lead in _LEAD:
        if core.startswith(lead):
            core = core[len(lead) :]
            break
    if n.startswith(q) or core.startswith(q):
        return 4.0 + len(q) / max(len(n), 1)
    if q in n:
        return 3.0 + len(q) / max(len(n), 1)
    q_tokens = q.split()
    line_tokens = n.split()
    pos = 0
    ordered = True
    for tok in q_tokens:
        while pos < len(line_tokens) and line_tokens[pos] != tok:
            pos += 1
        if pos == len(line_tokens):
            ordered = False
            break
        pos += 1
    if ordered:
        return 2.0 + len(q_tokens) / max(len(line_tokens), 1)
    content = _content_tokens(query)
    if len(content) >= 2 and all(tok in set(line_tokens) for tok in content):
        return 1.0 + len(content) / max(len(line_tokens), 1)
    return 0.0


def rank_lyric_matches(
    query: str,
    songs: list[dict],
    *,
    limit: int = 4,
) -> list[tuple[float, str, str]]:
    scored: list[tuple[float, str, str]] = []
    seen: set[str] = set()
    for song in songs:
        title = str(song.get("title") or "")
        for line in song_lines(song):
            key = normalize_lyric(line)
            if not key or key in seen:
                continue
            score = lyric_match_score(query, line)
            if score <= 0:
                continue
            seen.add(key)
            scored.append((score, title, line))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[:limit]


def match_lyric_stem(
    query: str,
    *,
    catalog_path: Path | None = None,
    songs: list[dict] | None = None,
    limit: int = 4,
) -> str | None:
    """Return catalog lines when the user starts or quotes a lyric.

    A normal question stays chat unless the words themselves quote a line.
    """
    catalog = songs if songs is not None else load_songs(catalog_path)
    hits = rank_lyric_matches(query, catalog, limit=limit)
    if not hits:
        return None
    best = hits[0][0]
    if _looks_like_question(query) and best < 3.0:
        return None
    if best < 1.0:
        return None
    return "\n".join(line for _score, _title, line in hits)
