"""Durable notes about the person in the chat, stored on this machine."""

from __future__ import annotations

import json
import re
from pathlib import Path

from yeat_gpt.config import MEMORY_PATH

_REMEMBER = re.compile(r"\bremember(?:\s+that)?\s+(.+)$", re.IGNORECASE)
_FORGET = re.compile(r"\bforget(?:\s+that)?\s+(.+)$", re.IGNORECASE)
_NAME = re.compile(
    r"\b(?:my name is|call me)\s+([A-Za-z][\w'-]{0,30})",
    re.IGNORECASE,
)
_FROM = re.compile(r"\bi(?:'m| am) from\s+([^.!?\n]+)", re.IGNORECASE)
_LIVE = re.compile(r"\bi live in\s+([^.!?\n]+)", re.IGNORECASE)
_LIKE = re.compile(r"\bi (?:like|love)\s+([^.!?\n]+)", re.IGNORECASE)


def load_facts(path: Path | None = None) -> list[str]:
    target = path or MEMORY_PATH
    if not target.is_file():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    facts = payload.get("facts") if isinstance(payload, dict) else payload
    if not isinstance(facts, list):
        return []
    return [str(item).strip() for item in facts if str(item).strip()]


def save_facts(facts: list[str], path: Path | None = None) -> None:
    target = path or MEMORY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    clean: list[str] = []
    seen: set[str] = set()
    for fact in facts:
        text = " ".join(str(fact).split()).strip(" .")
        key = text.casefold()
        if not text or key in seen:
            continue
        seen.add(key)
        clean.append(text)
    target.write_text(json.dumps({"facts": clean}, indent=2) + "\n", encoding="utf-8")


def extract_facts(user: str) -> list[str]:
    text = user.strip()
    found: list[str] = []
    remembered = _REMEMBER.search(text)
    if remembered:
        found.append(remembered.group(1).strip(" ."))
    name = _NAME.search(text)
    if name:
        found.append(f"their name is {name.group(1)}")
    origin = _FROM.search(text)
    if origin:
        found.append(f"they are from {origin.group(1).strip()}")
    live = _LIVE.search(text)
    if live:
        found.append(f"they live in {live.group(1).strip()}")
    like = _LIKE.search(text)
    if like:
        found.append(f"they like {like.group(1).strip()}")
    return [item for item in found if item]


def forget_facts(user: str, facts: list[str]) -> list[str]:
    match = _FORGET.search(user.strip())
    if not match:
        return facts
    needle = match.group(1).strip(" .").casefold()
    if needle in {"everything", "all", "that"}:
        return []
    return [fact for fact in facts if needle not in fact.casefold()]


def remember_turn(user: str, path: Path | None = None) -> list[str]:
    facts = forget_facts(user, load_facts(path))
    facts.extend(extract_facts(user))
    save_facts(facts, path)
    return load_facts(path)


def recall_facts(user: str, path: Path | None = None, *, limit: int = 8) -> list[str]:
    facts = load_facts(path)
    if not facts:
        return []
    tokens = {tok for tok in re.findall(r"[a-z0-9']{3,}", user.casefold())}
    picked: list[str] = []
    for fact in facts:
        low = fact.casefold()
        if low.startswith("their name is ") or any(tok in low for tok in tokens):
            picked.append(fact)
    if not picked:
        picked = facts[:limit]
    return picked[:limit]


def memory_prompt(facts: list[str]) -> str:
    if not facts:
        return ""
    lines = "\n".join(f"- {fact}" for fact in facts)
    return (
        "What you remember about this person:\n"
        f"{lines}\n"
        "Use it naturally if it fits. Stay in voice. Do not mention memory or tools."
    )
