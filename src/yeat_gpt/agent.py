"""Model-driven tool loop. The persona model chooses tools. The host runs them."""

from __future__ import annotations

from pathlib import Path

from yeat_gpt.config import MEMORY_PATH
from yeat_gpt.eval_score import clean_reply
from yeat_gpt.lyrics import load_songs
from yeat_gpt.tools import parse_tool_calls, run_tool

MAX_TOOL_ROUNDS = 4


def run_turn(
    user: str,
    history: list[dict],
    backend,
    *,
    songs: list[dict] | None = None,
    memory_path: Path | None = None,
    remember: bool = True,
    search_fn=None,
) -> str:
    """Let the model call tools, then return its final spoken reply."""
    _ = (user, remember)
    catalog = songs if songs is not None else load_songs()
    path = memory_path or MEMORY_PATH
    messages = [dict(message) for message in history]
    raw = ""
    for _ in range(MAX_TOOL_ROUNDS):
        raw = backend(messages) or ""
        calls = parse_tool_calls(raw)
        if not calls:
            return clean_reply(raw)
        messages.append(
            {
                "role": "assistant",
                "content": raw,
                "tool_calls": [
                    {
                        "type": "function",
                        "function": {"name": call["name"], "arguments": call["arguments"]},
                    }
                    for call in calls
                ],
            }
        )
        for call in calls:
            kwargs = {"songs": catalog, "memory_path": path}
            if search_fn is not None:
                kwargs["search_fn"] = search_fn
            result = run_tool(call["name"], call["arguments"], **kwargs)
            messages.append({"role": "tool", "name": call["name"], "content": result})
    raw = backend(messages) or ""
    if not parse_tool_calls(raw):
        return clean_reply(raw)
    spoken = clean_reply(raw)
    if spoken and "<" not in spoken and "{" not in spoken:
        return spoken
    for message in reversed(messages):
        if message.get("role") == "tool" and str(message.get("content") or "").strip():
            return str(message["content"]).strip()
    return spoken
