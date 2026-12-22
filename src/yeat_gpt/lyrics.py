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
    rng = random.Random(seed if seed is not None else query)
    song = pick_song(query, catalog, rng)
    if not song:
        return None
    chunk = consecutive_chunk(song_lines(song), rng)
    if not chunk:
        return None
    return "\n".join(chunk)


def maybe_bars_reply(user: str, **kwargs) -> str | None:
    if not user_asked_for_bars(user):
        return None
    return lookup_bars(user, **kwargs)
