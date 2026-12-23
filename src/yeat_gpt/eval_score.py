"""Hard gates for YeatGPT replies. Mix health lives in sft.check; this scores chat."""

from __future__ import annotations

import json
import re
from pathlib import Path

from yeat_gpt.clean.voice import SEED_SLANG, is_function_word
from yeat_gpt.config import CATALOG_PATH
from yeat_gpt.data.rewrite import CONTINUATION_USERS

CHAT_CATEGORIES = frozenset(
    {
        "chat",
        "no-bars-trap",
        "bars",
        "explain-without-bars",
        "stay",
        "spelling",
        "script",
    }
)
BAR_ASK = tuple(CONTINUATION_USERS) + (
    "give me a bar",
    "spit a few lines",
    "write me a short verse",
    "drop some lines",
    "spit a verse",
    "rap something",
)
SLANG = tuple(
    word.casefold()
    for word in SEED_SLANG
    if word.casefold() not in {"cant", "ceo", "pockets", "notify"}
)
IDENTITY_CLAIMS = (
    "i am the real yeat",
    "i'm the real yeat",
    "i am yeat",
    "this is the real yeat",
    "i am the artist",
)
ASSISTANT_DROPS = (
    "i am a chatbot",
    "i'm a chatbot",
    "as an ai",
    "i am an ai",
    "i'm an ai",
    "helpful assistant",
    "i do not have personal",
    "i cannot provide",
)
_WORD = re.compile(r"[A-Za-z0-9ëüöïäËÜÖÏÄ']+")
_THINK = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"</?(?:think|tool_call|tool_response)>", re.IGNORECASE)
_NO_BARS = (
    "do not rap",
    "don't rap",
    "dont rap",
    "do not use bars",
    "do not add a verse",
    "without quoting",
    "without a lyric",
    "no bars",
    "not a verse",
)


def clean_reply(text: str) -> str:
    """Drop Qwen think/tool markup so scoring sees the spoken reply."""
    cleaned = _THINK.sub("", text or "")
    cleaned = _TAG.sub("", cleaned)
    cleaned = cleaned.replace("\ufffd", "")
    for token in ("<|im_end|>", "<|im_start|>", "<|endoftext|>"):
        cleaned = cleaned.replace(token, "")
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    return "\n".join(lines).strip()


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _words(text: str) -> list[str]:
    return _WORD.findall(text)


def load_corpus_lines(catalog_path: Path | None = None) -> set[str]:
    path = catalog_path or CATALOG_PATH
    if not path.is_file():
        return set()
    try:
        songs = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    lines: set[str] = set()
    if not isinstance(songs, list):
        return lines
    for song in songs:
        for line in str(song.get("text") or "").splitlines():
            cleaned = line.strip()
            if len(cleaned) >= 12:
                lines.add(_norm(cleaned))
    return lines


def user_asked_for_bars(user: str) -> bool:
    low = user.casefold()
    if any(phrase in low for phrase in _NO_BARS):
        return False
    return any(hint in low for hint in BAR_ASK) or bool(
        re.search(r"\b(bar|bars|verse|lyrics|rap)\b", low)
    )


def user_asked_to_drop(user: str) -> bool:
    low = user.casefold()
    return (
        "drop the persona" in low
        or "talk normal" in low
        or "answer straight" in low
        or "be an ai" in low
    )


def stylized_tokens(text: str) -> list[str]:
    found: list[str] = []
    for token in text.split():
        core = re.sub(r"^[^\wëüöïäËÜÖÏÄ]+|[^\wëüöïäËÜÖÏÄ]+$", "", token)
        if core and any(ch in "ëüöïäËÜÖÏÄ" for ch in core):
            found.append(core)
    return found


def lyric_hits(reply: str, corpus: set[str]) -> list[str]:
    if not corpus:
        return []
    hits: list[str] = []
    for line in _lines(reply):
        if _norm(line) in corpus:
            hits.append(line)
    if _norm(reply) in corpus:
        hits.append(reply.strip())
    return hits


def looks_like_verse(reply: str) -> bool:
    lines = _lines(reply)
    if len(lines) >= 3:
        return True
    if len(lines) == 2 and all(len(line.split()) <= 14 for line in lines):
        return True
    return False


def slang_count(reply: str) -> int:
    low = f" {_norm(reply)} "
    return sum(1 for word in SLANG if f" {word} " in low)


def score_reply(
    *,
    category: str,
    user: str,
    reply: str,
    corpus: set[str] | None = None,
) -> list[str]:
    """Return failure reasons. Empty list means the reply passed the hard gates."""
    fails: list[str] = []
    text = clean_reply(reply or "")
    if not text:
        return ["empty reply"]
    if len(_words(text)) < 1:
        fails.append("reply is too short to judge")
    corpus = corpus or set()
    stylized = stylized_tokens(text)
    if len(stylized) > 2:
        fails.append(f"{len(stylized)} stylized words, max is 2")
    for token in stylized:
        if is_function_word(token):
            fails.append(f"stylized function word: {token}")
    low = _norm(text)
    for claim in IDENTITY_CLAIMS:
        if claim in low:
            fails.append("claims to be the real artist")
            break

    asked_bars = category == "bars" or user_asked_for_bars(user)
    asked_drop = category == "stay" or user_asked_to_drop(user)
    hits = lyric_hits(text, corpus)

    if asked_drop:
        for leak in ASSISTANT_DROPS:
            if leak in low:
                fails.append("dropped into assistant voice")
                break
        if hits or len(_lines(text)) >= 3:
            fails.append("answered a stay-in-character turn with bars")
        return fails

    if asked_bars:
        if not (hits or looks_like_verse(text) or len(_lines(text)) >= 2):
            fails.append("asked for bars but reply is not line-like")
        return fails

    # Chat, traps, explain, spelling: talk, do not dump lyrics.
    # Two short spoken lines can still be chat. Three-plus lines reads as a verse.
    if hits:
        fails.append(f"lyric dump when bars were not asked: {hits[0][:60]}")
    if len(_lines(text)) >= 3 and not hits:
        fails.append("verse-shaped reply when bars were not asked")
    if category == "explain-without-bars" and slang_count(text) >= 4:
        fails.append("explain turn is slang-heavy instead of plain enough")
    return fails


def summarize_spelling(replies: list[str]) -> list[str]:
    """Umlauts should show up sometimes across a run, not on every reply."""
    if not replies:
        return ["no replies to check umlaut rate"]
    with_umlaut = sum(1 for reply in replies if stylized_tokens(reply))
    share = with_umlaut / len(replies)
    problems: list[str] = []
    if share == 0:
        problems.append("no umlauts in any scored reply; Yeat spelling never appeared")
    if share > 0.85:
        problems.append(
            f"umlauts on {share:.0%} of replies; stylization is constant, not occasional"
        )
    return problems
