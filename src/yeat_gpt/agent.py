"""Host-side agent. Tools run here because the persona adapter is a chat model.

The fine-tune was not trained to emit tool calls. The agent picks a tool,
then the persona model only speaks when the turn is ordinary chat.
"""

from __future__ import annotations

from pathlib import Path

from yeat_gpt.eval_score import clean_reply
from yeat_gpt.lyrics import match_lyric_stem, maybe_bars_reply
from yeat_gpt.memory import memory_prompt, recall_facts, remember_turn

TOOLS = ("lyric_bank", "memory_recall", "memory_remember")


def _with_memory(history: list[dict], facts: list[str]) -> list[dict]:
    note = memory_prompt(facts)
    if not note or not history:
        return history
    packed = [dict(message) for message in history]
    if packed[0].get("role") == "system":
        packed[0]["content"] = f"{packed[0].get('content', '').rstrip()}\n\n{note}"
    else:
        packed.insert(0, {"role": "system", "content": note})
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
    facts = recall_facts(user, memory_path)
    reply = clean_reply(backend(_with_memory(history, facts)))
    if remember:
        remember_turn(user, memory_path)
    return reply
