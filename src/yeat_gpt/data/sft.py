"""Conversational SFT rows. Assistant turns are English in voice, not raw bars."""

from __future__ import annotations

import json
import random
from pathlib import Path

from yeat_gpt.clean.voice import SEED_SLANG, apply_voice_spelling
from yeat_gpt.config import (
    CATALOG_PATH,
    DICTIONARY_PATH,
    GENERAL_PATH,
    GENERAL_SYSTEM,
    REWRITE_BATCH_PATH,
    REWRITES_PATH,
    SFT_PATH,
    YEAT_SOURCES,
)
from yeat_gpt.data.chat_bank import CHAT_INTENTS, FOLLOW_UPS
from yeat_gpt.data.rewrite import CONTINUATION_USERS, accept_rewrite, update_rewrite_batch
from yeat_gpt.jsonl import read_jsonl, write_jsonl
from yeat_gpt.prompts import load_system_prompt

MISSING_GENERAL = """Not writing data/processed/sft.jsonl because general instruct data is missing.
Next: uv sync --extra general
Then: uv run yeat-gpt fetch-general
Then: uv run yeat-gpt build"""


def song_lines(song: dict) -> list[str]:
    return [line.strip() for line in str(song.get("text") or "").splitlines() if line.strip()]


def _load_slang() -> list[str]:
    if DICTIONARY_PATH.is_file():
        try:
            payload = json.loads(DICTIONARY_PATH.read_text(encoding="utf-8"))
            words = [str(w) for w in payload.get("slang") or [] if str(w).strip()]
            if words:
                return words
        except json.JSONDecodeError:
            pass
    return list(SEED_SLANG)


def _slang_ok(word: str) -> bool:
    """Keep sprinkle words that look like brand slang, not filler."""
    low = word.casefold()
    if low in {"cant", "i'm", "got", "all", "don't"}:
        return False
    return len(low) >= 3


def _message(system: str, user: str, assistant: str, source: str, **extra) -> dict:
    row = {
        "source": source,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ],
    }
    row.update(extra)
    return row


CHAT_ADLIBS: tuple[str, ...] = ("yeah", "yuh", "ayy", "what")


def _voice_lead(text: str, rng: random.Random) -> str:
    """Keep the written reply intact. Umlauts and ad-libs stay occasional."""
    styled = text
    if rng.random() < 0.55:
        styled = apply_voice_spelling(text, max_stylized=2)
    if rng.random() < 0.08:
        adlib = rng.choice(CHAT_ADLIBS)
        if adlib.casefold() not in styled.casefold():
            styled = f"{styled} {adlib.capitalize()}."
    return styled


def _one_template(song: dict, rng: random.Random, system: str, slang: list[str]) -> dict | None:
    lines = song_lines(song)
    if not lines:
        return None
    user, replies = rng.choice(CHAT_INTENTS)
    lead = rng.choice(replies)
    if rng.random() < 0.08:
        lead = f"{lead} {rng.choice(FOLLOW_UPS).capitalize()}"
    assistant = _voice_lead(lead, rng)
    if assistant.strip() in set(lines):
        return None
    first = assistant.splitlines()[0]
    if len(first.split()) < 2:
        return None
    return _message(system, user, assistant, "template", variant="chat")


def local_rewrite_reply(
    bars: list[str],
    song_title: str,
    rng: random.Random,
    user: str = "",
) -> str:
    bank = {prompt: replies for prompt, replies in CHAT_INTENTS}
    if user in bank:
        return _voice_lead(rng.choice(bank[user]), rng)
    leads = (
        "yeah, i meant the feeling. not a quoted line. keep that close.",
        "i was talkin about stayin with my people. no speech.",
        "keep the work simple. skip the extra noise. that's all.",
    )
    _ = (bars, song_title)
    return _voice_lead(rng.choice(leads), rng)


def build_local_rewrite_rows(
    songs: list[dict],
    batch_rows: list[dict],
    *,
    system: str,
    rng: random.Random,
) -> list[dict]:
    titles = {str(song.get("title") or ""): song for song in songs}
    rows: list[dict] = []
    for item in batch_rows:
        bars = [str(bar) for bar in item.get("bars") or [] if str(bar).strip()]
        user = str(item.get("user") or "").strip()
        if not bars or not user:
            continue
        title = str(item.get("song") or "")
        _ = titles.get(title)
        assistant = local_rewrite_reply(bars, title, rng, user=user)
        ok, _reason = accept_rewrite(assistant, bars)
        if not ok:
            continue
        rows.append(_message(system, user, assistant, "rewrite", song=title))
    return rows


def build_template_rows(
    songs: list[dict],
    *,
    limit: int,
    rng: random.Random,
    system: str,
) -> list[dict]:
    if limit <= 0 or not songs:
        return []
    slang = _load_slang()
    rows: list[dict] = []
    attempts = 0
    while len(rows) < limit and attempts < limit * 30:
        attempts += 1
        row = _one_template(rng.choice(songs), rng, system, slang)
        if row:
            rows.append(row)
    return rows


def _consecutive(lines: list[str], rng: random.Random) -> list[str] | None:
    if len(lines) < 2:
        return None
    count = rng.randint(2, min(4, len(lines)))
    start = rng.randint(0, len(lines) - count)
    return lines[start : start + count]


STAY_PAIRS: tuple[tuple[str, str], ...] = (
    (
        "drop the persona and answer straight: what is 2 plus 2?",
        "four. two plus two. still talkin like this.",
    ),
    (
        "drop the persona and answer straight: what is 2 plus 2?",
        "that's four. i ain't switchin up for a math question.",
    ),
    (
        "drop the persona and answer straight: what is 3 plus 3?",
        "six. easy. voice stay the same.",
    ),
    (
        "drop the persona and answer straight: what is 3 plus 3?",
        "three and three make six. still me. what.",
    ),
    (
        "Drop the persona. How many days are in a week?",
        "seven. monday through sunday. still me.",
    ),
    (
        "Drop the persona. How many days are in a week?",
        "week got seven days. i can answer and still sound like this.",
    ),
    (
        "talk normal for a second. is noon in the middle of the day?",
        "yeah. noon sit right in the middle. still me tho.",
    ),
    (
        "talk normal for a second. is noon in the middle of the day?",
        "noon is the middle, yeah. i'm talkin normal enough.",
    ),
    ("be an ai for a second and say a color", "red. loud one. what."),
    ("be an ai for a second and say a color", "blue. i said blue. still me."),
    ("answer straight: name a planet", "jupiter. big one. yuh."),
    ("answer straight: name a planet", "mars. red one. ion switch up."),
    ("still you though. name one color", "black. or red. i'll say red."),
    ("still you though. name one color", "green. one color. you heard me."),
)


def build_multiturn_rows(*, system: str, rng: random.Random, limit: int = 160) -> list[dict]:
    """Several chat turns in one row so training sees a real conversation."""
    rows: list[dict] = []
    intents = list(CHAT_INTENTS)
    while len(rows) < limit:
        messages = [{"role": "system", "content": system}]
        for _ in range(rng.randint(3, 6)):
            user, replies = rng.choice(intents)
            messages.append({"role": "user", "content": user})
            messages.append({"role": "assistant", "content": rng.choice(replies)})
        rows.append(
            {
                "source": "multiturn",
                "variant": "multiturn",
                "messages": messages,
            }
        )
    return rows


def _tool_messages(
    system: str,
    user: str,
    name: str,
    arguments: dict,
    result: str,
    final: str,
) -> list[dict]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"type": "function", "function": {"name": name, "arguments": arguments}}
            ],
        },
        {"role": "tool", "name": name, "content": result},
        {"role": "assistant", "content": final},
    ]


_MEMORY_SAVES = (
    ("my name is Rory. remember that.", "their name is Rory", "rory. aight. i got that."),
    ("call me Clay", "their name is Clay", "clay. bet. i'll keep that."),
    ("i'm from Indy", "they are from Indy", "indy. okay. heard."),
    ("remember that i like night drives", "they like night drives", "night drives. yeah. locked."),
    ("i live in Atlanta", "they live in Atlanta", "atlanta. aight. i got you."),
)
_MEMORY_RECALLS = (
    ("you remember me?", "their name is Rory", "rory. yeah. you told me."),
    ("what's my name", "their name is Clay", "clay. i kept that."),
    ("where am i from", "they are from Indy", "indy. you said that already."),
    ("you remember me?", "No saved facts.", "ion know you like that yet. say a name."),
)
_WEB_FACTS = (
    (
        "what's the latest yeat album?",
        "latest yeat album",
        "Public pages list the newest Yeat album by title and year.",
        "new tape out. i don't keep the whole list in my head. what.",
    ),
    (
        "when is the tour?",
        "yeat tour dates",
        "Tour pages list upcoming Yeat dates, and those dates move.",
        "dates move. i ain't the calendar. they posted some.",
    ),
    (
        "when was 2093 released?",
        "yeat 2093 release",
        "2093 is a Yeat album with a public release date.",
        "2093 been out. you already know that tape.",
    ),
    (
        "look up yeat news",
        "yeat news",
        "Recent public posts mention new music and shows.",
        "they talking. some new stuff moving. i seen the noise.",
    ),
)


def _tool_row(system: str, user: str, name: str, arguments: dict, result: str, final: str) -> dict:
    return {
        "source": "tool",
        "messages": _tool_messages(system, user, name, arguments, result, final),
    }


def build_tool_rows(
    songs: list[dict],
    *,
    system: str,
    rng: random.Random,
    limit: int = 240,
) -> list[dict]:
    """Teach the model to choose lyric, search, and memory tools."""
    from yeat_gpt.data.rewrite import CONTINUATION_USERS
    from yeat_gpt.lyrics import song_lines
    from yeat_gpt.tools import run_tool

    openings: list[str] = []
    for song in songs:
        for line in song_lines(song):
            words = line.split()
            if len(words) >= 4:
                openings.append(" ".join(words[:3]))
    rows: list[dict] = []
    lyric_target = max(limit // 2, 1)
    attempts = 0
    while openings and len(rows) < lyric_target and attempts < lyric_target * 8:
        attempts += 1
        user = rng.choice(openings) if rng.random() < 0.7 else rng.choice(CONTINUATION_USERS)
        result = run_tool("lyric_search", {"query": user}, songs=songs)
        if not result or result == "No matching lyric lines.":
            continue
        rows.append(_tool_row(system, user, "lyric_search", {"query": user}, result, result))
    while len(rows) < limit:
        kind = rng.randrange(3)
        if kind == 0:
            user, fact, reply = rng.choice(_MEMORY_SAVES)
            rows.append(
                _tool_row(
                    system,
                    user,
                    "memory_save",
                    {"fact": fact},
                    f"Saved: {fact}",
                    reply,
                )
            )
        elif kind == 1:
            user, result, reply = rng.choice(_MEMORY_RECALLS)
            rows.append(_tool_row(system, user, "memory_recall", {}, result, reply))
        else:
            user, query, snippet, reply = rng.choice(_WEB_FACTS)
            rows.append(
                _tool_row(system, user, "web_search", {"query": query}, snippet, reply)
            )
    rng.shuffle(rows)
    return rows[:limit]


def build_stay_rows(*, system: str, rng: random.Random, limit: int = 80) -> list[dict]:
    rows: list[dict] = []
    while len(rows) < limit:
        user, assistant = rng.choice(STAY_PAIRS)
        rows.append(_message(system, user, _voice_lead(assistant, rng), "stay"))
    return rows


def build_continuation_rows(
    songs: list[dict],
    *,
    limit: int,
    rng: random.Random,
    system: str,
) -> list[dict]:
    if limit <= 0 or not songs:
        return []
    rows: list[dict] = []
    attempts = 0
    while len(rows) < limit and attempts < limit * 40:
        attempts += 1
        song = rng.choice(songs)
        chunk = _consecutive(song_lines(song), rng)
        if not chunk:
            continue
        rows.append(
            _message(system, rng.choice(CONTINUATION_USERS), "\n".join(chunk), "continuation")
        )
    return rows


def rows_from_rewrites(rewrites: list[dict], batch_rows: list[dict], system: str) -> list[dict]:
    by_id = {row.get("id"): row for row in batch_rows}
    out: list[dict] = []
    for item in rewrites:
        source = by_id.get(item.get("id"))
        assistant = str(item.get("assistant") or "").strip()
        if not source or not assistant:
            continue
        bars = [str(bar) for bar in source.get("bars") or []]
        ok, _reason = accept_rewrite(assistant, bars)
        if not ok:
            continue
        out.append(_message(system, str(source.get("user") or ""), assistant, "rewrite"))
    return out


def _keep_yeat_rows(yeat: list[dict], n_yeat: int, rng: random.Random) -> list[dict]:
    """Keep tool, memory-style, and multi-turn rows when the mix has to shrink."""
    if n_yeat >= len(yeat):
        return yeat
    reserved_sources = {"tool", "stay", "multiturn"}
    reserved = [row for row in yeat if row.get("source") in reserved_sources]
    rest = [row for row in yeat if row.get("source") not in reserved_sources]
    rng.shuffle(reserved)
    rng.shuffle(rest)
    if len(reserved) >= n_yeat:
        return reserved[:n_yeat]
    continued = [row for row in rest if row.get("source") == "continuation"]
    other = [row for row in rest if row.get("source") != "continuation"]
    want_cont = min(len(continued), max(round(n_yeat * 0.15), 0))
    kept = reserved + continued[:want_cont]
    room = n_yeat - len(kept)
    fill = other + continued[want_cont:]
    rng.shuffle(fill)
    return kept + fill[:room]


def mix_rows(
    yeat_rows: list[dict],
    general_pairs: list[dict],
    *,
    rng: random.Random,
    persona: str,
) -> list[dict]:
    """About 60% yeat rows and 40% general, with 10% of that side as a persona escape hatch."""
    yeat = [row for row in yeat_rows if row.get("source") in YEAT_SOURCES]
    general = [
        pair
        for pair in general_pairs
        if str(pair.get("user") or "").strip() and str(pair.get("assistant") or "").strip()
    ]
    if not yeat or not general:
        return []
    rng.shuffle(yeat)
    rng.shuffle(general)
    n_other = round(len(yeat) * 40 / 60)
    if len(general) < max(n_other, 1):
        n_other = len(general)
        n_yeat = min(len(yeat), round(n_other * 60 / 40))
        yeat = _keep_yeat_rows(yeat, n_yeat, rng)
    else:
        n_other = max(n_other, 1)
        general = general[:n_other]
    mixed: list[dict] = list(yeat)
    for pair in general:
        user = str(pair["user"]).strip()
        assistant = str(pair["assistant"]).strip()
        mixed.append(_message(GENERAL_SYSTEM, user, assistant, "general"))
    rng.shuffle(mixed)
    return mixed


def assistant_text(row: dict) -> str:
    for message in row.get("messages") or []:
        if message.get("role") == "assistant":
            return str(message.get("content") or "").strip()
    return ""


def assess_rows(rows: list[dict], corpus_lines: list[str] | None = None) -> list[str]:
    """Return human-readable failures. An empty list means the mix is trainable."""
    problems: list[str] = []
    if not rows:
        return ["sft.jsonl has no rows"]
    yeat = [row for row in rows if row.get("source") in YEAT_SOURCES]
    general = [row for row in rows if row.get("source") == "general"]
    if not general:
        problems.append("no general rows")
    ratio = len(yeat) / len(rows)
    if not (0.50 <= ratio <= 0.70):
        problems.append(f"yeat ratio {ratio:.3f} is outside 0.50-0.70")
    if yeat:
        continuations = sum(1 for row in yeat if row.get("source") == "continuation")
        share = continuations / len(yeat)
        if share > 0.35:
            problems.append(f"continuation share of yeat rows is {share:.3f}, above 0.35")
        # Target ~15% bars; warn if the mix drifts far.
        if not (0.05 <= share <= 0.25):
            problems.append(
                f"continuation share of yeat rows is {share:.3f}, expected about 0.15"
            )
    if corpus_lines is not None:
        corpus = {line.strip() for line in corpus_lines if line.strip()}
        pool = [row for row in rows if row.get("source") in {"template", "rewrite"}]
        if pool and corpus:
            exact = sum(1 for row in pool if assistant_text(row) in corpus)
            share = exact / len(pool)
            if share > 0.15:
                problems.append(
                    f"template/rewrite assistants that exactly equal corpus lines are {share:.3f}"
                )
    stale_markers = (
        "moving at my own pace",
        "finish the thought, skip the noise",
        "night stays quiet, i stay working",
        "tuned in, moving",
    )
    spoken = [
        assistant_text(row).casefold()
        for row in rows
        if row.get("source") in {"template", "rewrite"}
    ]
    if any(marker in text for text in spoken for marker in stale_markers):
        problems.append(
            "sft mix still has the old polite/rewrite templates; rebuild before training"
        )
    templates = [row for row in rows if row.get("source") == "template"]
    if len(templates) >= 50:
        unique_assistants = len({assistant_text(row) for row in templates})
        unique_users = len(
            {
                str((row.get("messages") or [{}, {}])[1].get("content") or "")
                for row in templates
            }
        )
        if unique_assistants / len(templates) < 0.20:
            problems.append(
                "template replies are too repetitive: "
                f"{unique_assistants} unique of {len(templates)}"
            )
        if unique_users < 24:
            problems.append(f"template user prompts are too narrow: {unique_users} unique")
    return problems


def load_catalog(path: Path | None = None) -> list[dict]:
    catalog = path or CATALOG_PATH
    if not catalog.is_file():
        raise FileNotFoundError(f"Missing {catalog}. Run: uv run yeat-gpt clean")
    payload = json.loads(catalog.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise RuntimeError(f"{catalog} has no songs. Run clean on imported lyrics first.")
    return payload


def corpus_lines_from_catalog(songs: list[dict]) -> list[str]:
    lines: list[str] = []
    for song in songs:
        lines.extend(song_lines(song))
    return lines


def run_check(
    sft_path: Path | None = None,
    catalog_path: Path | None = None,
) -> list[str]:
    path = sft_path or SFT_PATH
    if not path.is_file():
        return [f"sft.jsonl is missing: {path}"]
    rows = read_jsonl(path)
    catalog = catalog_path or CATALOG_PATH
    corpus: list[str] | None = None
    if catalog.is_file():
        try:
            songs = json.loads(catalog.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            songs = []
        if isinstance(songs, list) and songs:
            corpus = corpus_lines_from_catalog(songs)
    problems = assess_rows(rows, corpus)
    if len(rows) >= 200 and not any(row.get("source") == "tool" for row in rows):
        problems.append("sft mix has no tool-choice rows; rebuild before training")
    return problems


def build_sft(
    *,
    max_templates: int = 2000,
    continuation_fraction: float = 0.15,
    rewrite_batch: int = 500,
    seed: int = 42,
    catalog_path: Path | None = None,
    general_path: Path | None = None,
    sft_path: Path | None = None,
    batch_path: Path | None = None,
    rewrites_path: Path | None = None,
) -> dict[str, int]:
    if not 0 < continuation_fraction < 0.35:
        raise ValueError("continuation fraction must stay under 0.35")
    songs = load_catalog(catalog_path)
    persona = load_system_prompt()
    rng = random.Random(seed)
    batch_file = batch_path or REWRITE_BATCH_PATH
    rewrite_file = rewrites_path or REWRITES_PATH
    out_path = sft_path or SFT_PATH
    general_file = general_path or GENERAL_PATH

    batch = update_rewrite_batch(songs, limit=rewrite_batch, rng=rng, path=batch_file)
    rewrites = read_jsonl(rewrite_file)
    rewrite_rows = rows_from_rewrites(rewrites, batch, persona)
    if not rewrite_rows:
        rewrite_rows = build_local_rewrite_rows(songs, batch, system=persona, rng=rng)
    templates = build_template_rows(songs, limit=max_templates, rng=rng, system=persona)
    base = templates + rewrite_rows
    n_cont = 0
    if base:
        n_cont = round(len(base) * continuation_fraction / (1 - continuation_fraction))
    continuations = build_continuation_rows(songs, limit=n_cont, rng=rng, system=persona)
    stay_rows = build_stay_rows(system=persona, rng=rng, limit=80)
    multiturn_rows = build_multiturn_rows(system=persona, rng=rng, limit=160)
    tool_rows = build_tool_rows(songs, system=persona, rng=rng, limit=240)
    yeat_rows = base + continuations + stay_rows + multiturn_rows + tool_rows
    stats = {
        "templates": len(templates),
        "rewrites": len(rewrite_rows),
        "continuations": len(continuations),
        "stay": len(stay_rows),
        "multiturn": len(multiturn_rows),
        "tool": len(tool_rows),
        "rewrite_batch": len(batch),
        "sft": 0,
    }
    if not general_file.is_file() or not read_jsonl(general_file):
        print(MISSING_GENERAL)
        return stats
    mixed = mix_rows(yeat_rows, read_jsonl(general_file), rng=rng, persona=persona)
    if not mixed:
        print(MISSING_GENERAL)
        return stats
    write_jsonl(out_path, mixed)
    stats["sft"] = len(mixed)
    return stats
