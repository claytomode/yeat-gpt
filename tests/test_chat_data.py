import random

from yeat_gpt.data.chat_bank import CHAT_INTENTS
from yeat_gpt.data.sft import (
    assess_rows,
    build_local_rewrite_rows,
    build_template_rows,
    local_rewrite_reply,
)
from yeat_gpt.lyrics import lookup_bars, maybe_bars_reply

SONG = {
    "title": "Desk Lamp",
    "text": "\n".join(
        [
            "the blue lamp hums on the desk tonight",
            "I count the quiet cars along the block",
            "a paper cup is warm inside my hand",
            "the hallway light clicks off behind the door",
        ]
    ),
}


def test_chat_bank_is_wide_and_first_person():
    users = [user for user, _replies in CHAT_INTENTS]
    replies = [reply for _user, group in CHAT_INTENTS for reply in group]
    assert len(users) >= 40
    assert len(set(users)) == len(users)
    assert len(set(replies)) >= 80
    for reply in replies:
        assert len(reply.split()) >= 2
    blob = " ".join(replies).casefold()
    for token in ("twizzy", "tonka", "monëy", "geek", "perc", "rack"):
        assert token in blob
    sleepish = sum(blob.count(word) for word in ("sleep", "tired", "rest"))
    vibe = sum(blob.count(word) for word in ("twizzy", "tonka", "money", "monëy", "geek", "perc"))
    assert vibe > sleepish
    money_hits = sum(
        1
        for reply in replies
        if "money" in reply.casefold() or "monëy" in reply.casefold()
    )
    assert money_hits < len(replies) * 0.55
    slogan = sum(1 for reply in replies if reply.casefold().count(".") >= 4)
    assert slogan < len(replies) * 0.35
    assert all(len(reply.split()) >= 4 for reply in replies)
    stuffed = 0
    brand = ("tonka", "fried", "fake", "money", "twizzy", "geek", "truck", "perc")
    for reply in replies:
        hits = sum(1 for word in brand if word in reply.casefold())
        if hits >= 3:
            stuffed += 1
    assert stuffed == 0
    decide = dict(CHAT_INTENTS)["what can't you decide between"]
    assert not any("perc" in reply.casefold() for reply in decide)
    users = {user for user, _replies in CHAT_INTENTS}
    for prompt in (
        "How are you doing today?",
        "Talk to me for a second. What's on your mind?",
        "Describe your mood in normal sentences. Do not rap.",
        "Tell me why you like night drives, and do not use bars.",
        "ok stop rapping. just talk",
    ):
        assert prompt in users


def test_built_templates_are_not_a_tiny_canned_set():
    rows = build_template_rows([SONG], limit=80, rng=random.Random(0), system="persona")
    assistants = {row["messages"][2]["content"] for row in rows}
    users = {row["messages"][1]["content"] for row in rows}
    assert len(users) >= 24
    assert len(assistants) >= 30
    for row in rows:
        assistant = row["messages"][2]["content"]
        assert assistant.strip() not in SONG["text"]


def test_local_rewrite_is_chat_not_bars():
    bars = ["the blue lamp hums on the desk tonight"]
    text = local_rewrite_reply(bars, "Desk Lamp", random.Random(1), user="how was your night")
    assert len(text.split()) >= 4
    assert bars[0] not in text
    rows = build_local_rewrite_rows(
        [SONG],
        [{"user": "how was your night", "bars": bars, "song": "Desk Lamp"}],
        system="persona",
        rng=random.Random(2),
    )
    assert rows
    assert rows[0]["source"] == "rewrite"


def test_check_flags_repetitive_templates():
    rows = [
        {
            "source": "template",
            "messages": [
                {"role": "system", "content": "persona"},
                {"role": "user", "content": "how are you doing"},
                {"role": "assistant", "content": "I am good. Just been moving through the day."},
            ],
        }
        for _ in range(60)
    ] + [
        {
            "source": "general",
            "messages": [
                {"role": "system", "content": "help"},
                {"role": "user", "content": "What is rain?"},
                {"role": "assistant", "content": "Rain is water falling from clouds in drops."},
            ],
        }
        for _ in range(40)
    ]
    problems = assess_rows(rows)
    assert any("repetitive" in problem or "narrow" in problem for problem in problems)


def test_bar_lookup_returns_real_lines():
    text = lookup_bars("give me a bar about the desk lamp", songs=[SONG], seed=3)
    assert text
    for line in text.splitlines():
        assert line in SONG["text"]
    assert maybe_bars_reply("how are you doing", songs=[SONG]) is None
    assert maybe_bars_reply("give me a bar", songs=[SONG], seed=1)
