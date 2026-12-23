"""Host-side agent. Tools run here because the persona adapter is a chat model.

The fine-tune was not trained to emit tool calls. The agent picks a tool,
then the persona model only speaks when the turn is ordinary chat.
"""

from __future__ import annotations

from pathlib import Path

from yeat_gpt.eval_score import clean_reply
from yeat_gpt.lyrics import match_lyric_stem, maybe_bars_reply, search_lyrics
from yeat_gpt.memory import memory_prompt, recall_facts, remember_turn
from yeat_gpt.search import search_prompt, wants_web_search, web_search

TOOLS = (
    "lyric_bank",
    "lyric_vectors",
    "web_search",
    "memory_recall",
    "memory_remember",
)


def _with_notes(history: list[dict], notes: list[str]) -> list[dict]:
    extra = "\n\n".join(note for note in notes if note)
    if not extra or not history:
        return history
    packed = [dict(message) for message in history]
    if packed[0].get("role") == "system":
        packed[0]["content"] = f"{packed[0].get('content', '').rstrip()}\n\n{extra}"
    else:
        packed.insert(0, {"role": "system", "content": extra})
    return packed


def run_turn(
    user: str,
    history: list[dict],
    backend,
    *,
    songs: list[dict] | None = None,
    memory_path: Path | None = None,
    remember: bool = True,
) -> str:
    """Route one user turn through the lyric bank, memory, or the persona model."""
    lookup = {"songs": songs} if songs is not None else {}
    bars = maybe_bars_reply(user, **lookup)
    if bars:
        if remember:
            remember_turn(user, memory_path)
        return bars
    stem = match_lyric_stem(user, **lookup)
    if stem:
        if remember:
            remember_turn(user, memory_path)
        return stem
    notes = [memory_prompt(recall_facts(user, memory_path))]
    if wants_web_search(user):
        notes.append(search_prompt(web_search(user)))
    reply = clean_reply(backend(_with_notes(history, notes)))
    if remember:
        remember_turn(user, memory_path)
    return reply


def lyric_search_reply(query: str, songs: list[dict] | None = None) -> str | None:
    hits = search_lyrics(query, songs=songs)
    if not hits:
        return None
    return "\n".join(hit["line"] for hit in hits[:4])
