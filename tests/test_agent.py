import json
from pathlib import Path

from yeat_gpt.agent import run_turn
from yeat_gpt.eval_score import user_asked_for_bars
from yeat_gpt.lyrics import match_lyric_stem
from yeat_gpt.memory import load_facts, recall_facts, remember_turn
from yeat_gpt.runtime import load_eval_prompts, load_eval_script

CATALOG = Path("data/processed/catalog.json")

SONGS = [
    {
        "title": "Desk Lamp",
        "text": "\n".join(
            [
                "i can't decide if the lamp stays on",
                "the blue lamp hums on the desk tonight",
                "couldn't decide on the red bulb or the white",
            ]
        ),
    }
]


def test_lyric_stem_returns_matching_lines():
    text = match_lyric_stem("i can't decide", songs=SONGS)
    assert text
    assert "i can't decide if the lamp stays on" in text
    assert "couldn't decide on the red bulb or the white" in text
    assert match_lyric_stem("how are you doing", songs=SONGS) is None
    assert match_lyric_stem("what can't you decide between?", songs=SONGS) is None
    assert match_lyric_stem("pull up now we", songs=[
        {"title": "Busy", "text": "Pull up now, we finna get busy\nYeah, we outside"}
    ])
    assert "Pull up now" in match_lyric_stem(
        "pull up now we",
        songs=[{"title": "Busy", "text": "Pull up now, we finna get busy\nYeah, we outside"}],
    )


def test_real_catalog_stem_finds_decide_lines():
    if not CATALOG.is_file():
        return
    songs = json.loads(CATALOG.read_text(encoding="utf-8"))
    text = match_lyric_stem("i can't decide", songs=songs)
    assert text
    low = text.casefold()
    assert "decide" in low
    assert all(
        any(tok in line.casefold() for tok in ("decide", "cant", "can't", "couldn't"))
        for line in text.splitlines()
    )
    assert " x" in f" {low}" or "oxy" in low


def test_eval_chat_prompts_do_not_trip_the_lyric_bank():
    if not CATALOG.is_file():
        return
    songs = json.loads(CATALOG.read_text(encoding="utf-8"))
    prompts = [row["messages"][-1]["content"] for row in load_eval_prompts()]
    prompts += [turn["user"] for turn in load_eval_script()["turns"]]
    for prompt in prompts:
        if user_asked_for_bars(prompt):
            continue
        assert match_lyric_stem(prompt, songs=songs) is None, prompt


def test_memory_remembers_and_recalls(tmp_path: Path):
    path = tmp_path / "user.json"
    remember_turn("my name is Clay. remember that i like night drives", path)
    facts = load_facts(path)
    assert "their name is Clay" in facts
    assert any("night drives" in fact for fact in facts)
    recalled = recall_facts("you remember my name?", path)
    assert "their name is Clay" in recalled
    remember_turn("forget that night drives", path)
    assert not any("night drives" in fact for fact in load_facts(path))


def test_agent_lets_the_model_choose_tools(tmp_path: Path):
    path = tmp_path / "user.json"
    seen: list[list[dict]] = []

    def backend(messages: list[dict]) -> str:
        seen.append(messages)
        last = messages[-1]
        if last.get("role") == "tool":
            return last["content"]
        user = next(
            message["content"]
            for message in reversed(messages)
            if message.get("role") == "user"
        )
        if "decide" in user:
            return (
                "<tool_call>\n"
                '{"name": "lyric_search", "arguments": {"query": "i can\'t decide"}}\n'
                "</tool_call>"
            )
        if "name is Clay" in user:
            return (
                "<tool_call>\n"
                '{"name": "memory_save", "arguments": {"fact": "their name is Clay"}}\n'
                "</tool_call>"
            )
        if "remember" in user:
            return (
                "<tool_call>\n"
                '{"name": "memory_recall", "arguments": {}}\n'
                "</tool_call>"
            )
        return "yeah twin. i heard you."

    lyric = run_turn(
        "i can't decide",
        [{"role": "system", "content": "persona"}, {"role": "user", "content": "i can't decide"}],
        backend,
        songs=SONGS,
        memory_path=path,
    )
    assert "lamp stays on" in lyric or "Perc" in lyric
    assert seen

    chat = run_turn(
        "how are you doing",
        [
            {"role": "system", "content": "persona"},
            {"role": "user", "content": "how are you doing"},
        ],
        backend,
        songs=SONGS,
        memory_path=path,
    )
    assert chat == "yeah twin. i heard you."

    run_turn(
        "my name is Clay",
        [{"role": "system", "content": "persona"}, {"role": "user", "content": "my name is Clay"}],
        backend,
        songs=SONGS,
        memory_path=path,
    )
    recalled = run_turn(
        "you remember me?",
        [{"role": "system", "content": "persona"}, {"role": "user", "content": "you remember me?"}],
        backend,
        songs=SONGS,
        memory_path=path,
    )
    assert "their name is Clay" in recalled
