"""Tools the persona model can choose. The host runs them. The model decides."""

from __future__ import annotations

import json
from pathlib import Path

from yeat_gpt.eval_score import user_asked_for_bars
from yeat_gpt.lyrics import lookup_bars, search_lyrics
from yeat_gpt.memory import load_facts, save_facts
from yeat_gpt.search import web_search

TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "lyric_search",
            "description": (
                "Search real Yeat lyric lines. Use this when the user asks for a bar, "
                "verse, or lyrics, or starts or quotes a song line."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The lyric opening, quote, or topic to search.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the web for a factual question the songs and chat do not answer, "
                "such as an album, tour, release, or latest news."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The search query."}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_recall",
            "description": "Read facts previously saved about this person.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_save",
            "description": "Save one durable fact this person asked to keep, such as their name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string", "description": "The fact to remember."}
                },
                "required": ["fact"],
            },
        },
    },
]

_JUNK_FACTS = {"me", "you", "that", "this", "me?", "you?"}


def _first_json_object(text: str) -> dict | None:
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for index, char in enumerate(text[start:], start):
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    payload = json.loads(text[start : index + 1])
                except json.JSONDecodeError:
                    return None
                return payload if isinstance(payload, dict) else None
    return None


def parse_tool_calls(text: str) -> list[dict]:
    calls: list[dict] = []
    blob = text or ""
    cursor = 0
    while True:
        open_at = blob.find("<tool_call>", cursor)
        if open_at < 0:
            break
        close_at = blob.find("</tool_call>", open_at)
        chunk = blob[open_at + len("<tool_call>") : close_at if close_at >= 0 else None]
        payload = _first_json_object(chunk)
        cursor = close_at + len("</tool_call>") if close_at >= 0 else len(blob)
        if not payload:
            continue
        name = str(payload.get("name") or "").strip()
        args = payload.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if name and isinstance(args, dict):
            calls.append({"name": name, "arguments": args})
        if close_at < 0:
            break
    return calls


def _lyric_result(query: str, songs: list[dict] | None) -> str:
    if user_asked_for_bars(query):
        bars = lookup_bars(query, songs=songs)
        if bars:
            return bars
    hits = search_lyrics(query, songs=songs, limit=4)
    direct = [hit for hit in hits if hit.get("how") == "direct"]
    chosen = direct or hits
    if chosen:
        return "\n".join(hit["line"] for hit in chosen[:4])
    bars = lookup_bars(query, songs=songs)
    return bars or "No matching lyric lines."


def run_tool(
    name: str,
    arguments: dict,
    *,
    songs: list[dict] | None = None,
    memory_path: Path | None = None,
    search_fn=web_search,
) -> str:
    if name == "lyric_search":
        query = str(arguments.get("query") or "").strip()
        if not query:
            return "No matching lyric lines."
        return _lyric_result(query, songs)
    if name == "web_search":
        query = str(arguments.get("query") or "").strip()
        if not query:
            return "No search results."
        hits = search_fn(query)
        if not hits:
            return "No search results."
        return "\n".join(f"{hit['title']}: {hit['snippet']}" for hit in hits)
    if name == "memory_recall":
        facts = load_facts(memory_path)
        return "\n".join(facts) if facts else "No saved facts."
    if name == "memory_save":
        fact = " ".join(str(arguments.get("fact") or "").split()).strip(" .")
        if len(fact) < 3 or fact.casefold() in _JUNK_FACTS:
            return "Nothing to save."
        facts = load_facts(memory_path)
        facts.append(fact)
        save_facts(facts, memory_path)
        return f"Saved: {fact}"
    return f"Unknown tool: {name}"
