import random
from pathlib import Path

from yeat_gpt.data.sft import _keep_yeat_rows, build_tool_rows, mix_rows
from yeat_gpt.tools import parse_tool_calls, run_tool

SONGS = [
    {
        "title": "Desk Lamp",
        "text": "\n".join(
            [
                "the blue lamp hums on the desk tonight",
                "I count the quiet cars along the block",
                "a paper cup is warm inside my hand",
                "i can't decide if the lamp stays on",
            ]
        ),
    }
]


def test_parse_tool_calls_keeps_nested_arguments():
    text = (
        "<tool_call>\n"
        '{"name": "lyric_search", "arguments": {"query": "i can\'t decide"}}\n'
        "</tool_call>"
    )
    calls = parse_tool_calls(text)
    assert calls == [{"name": "lyric_search", "arguments": {"query": "i can't decide"}}]


def test_lyric_tool_returns_catalog_lines():
    bars = run_tool("lyric_search", {"query": "give me a bar"}, songs=SONGS)
    assert bars
    assert any(line in SONGS[0]["text"] for line in bars.splitlines())
    opened = run_tool("lyric_search", {"query": "i can't decide"}, songs=SONGS)
    assert "lamp stays on" in opened


def test_memory_tool_rejects_junk_and_saves_a_name(tmp_path: Path):
    path = tmp_path / "user.json"
    assert run_tool("memory_save", {"fact": "me?"}, memory_path=path) == "Nothing to save."
    saved = run_tool("memory_save", {"fact": "their name is Rory"}, memory_path=path)
    assert saved == "Saved: their name is Rory"
    assert "their name is Rory" in run_tool("memory_recall", {}, memory_path=path)


def test_tool_rows_cover_each_tool():
    rows = build_tool_rows(SONGS, system="persona", rng=random.Random(0), limit=24)
    names = set()
    for row in rows:
        assert row["source"] == "tool"
        roles = [message["role"] for message in row["messages"]]
        assert roles == ["system", "user", "assistant", "tool", "assistant"]
        call = row["messages"][2]["tool_calls"][0]["function"]
        names.add(call["name"])
        assert row["messages"][3]["content"]
        assert row["messages"][4]["content"]
    assert names == {"lyric_search", "web_search", "memory_recall", "memory_save"}


def test_mix_keeps_tool_rows_when_general_data_is_short():
    yeat = [
        {
            "source": "template",
            "messages": [
                {"role": "system", "content": "persona"},
                {"role": "user", "content": f"hey {index}"},
                {"role": "assistant", "content": "still here. what."},
            ],
        }
        for index in range(40)
    ]
    yeat.extend(
        {
            "source": "tool",
            "messages": [
                {"role": "system", "content": "persona"},
                {"role": "user", "content": "give me a bar"},
                {"role": "assistant", "content": "", "tool_calls": []},
                {"role": "tool", "name": "lyric_search", "content": "the blue lamp hums"},
                {"role": "assistant", "content": "the blue lamp hums"},
            ],
        }
        for _ in range(8)
    )
    kept = _keep_yeat_rows(yeat, 20, random.Random(1))
    assert sum(1 for row in kept if row["source"] == "tool") == 8
    general = [
        {"user": f"What is item {index}?", "assistant": f"Item {index} is a plain English answer."}
        for index in range(10)
    ]
    mixed = mix_rows(yeat, general, rng=random.Random(2), persona="persona")
    assert any(row["source"] == "tool" for row in mixed)
