import random

from yeat_gpt.data.sft import build_multiturn_rows
from yeat_gpt.train.infer import trim_messages


class FakeTokenizer:
    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
        parts = []
        for message in messages:
            parts.append(f"{message['role']}:{message['content']}")
        if add_generation_prompt:
            parts.append("assistant:")
        return "\n".join(parts)

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": list(text)}


def test_trim_keeps_system_and_newest_turns():
    messages = [{"role": "system", "content": "persona"}]
    for index in range(8):
        messages.append({"role": "user", "content": f"user turn {index} " + ("word " * 20)})
        messages.append({"role": "assistant", "content": f"reply {index} " + ("word " * 20)})
    trimmed = trim_messages(messages, FakeTokenizer(), budget=400)
    assert trimmed[0]["role"] == "system"
    assert trimmed[-1]["content"].startswith("reply 7")
    assert len(trimmed) < len(messages)
    assert trimmed[1]["role"] == "user"


def test_multiturn_rows_are_real_conversations():
    rows = build_multiturn_rows(system="persona", rng=random.Random(0), limit=6)
    assert len(rows) == 6
    for row in rows:
        roles = [message["role"] for message in row["messages"]]
        assert roles[0] == "system"
        assert roles.count("user") >= 3
        assert roles.count("user") == roles.count("assistant")
        assert row["variant"] == "multiturn"
