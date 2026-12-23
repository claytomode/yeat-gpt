import random

from yeat_gpt.data.sft import STAY_PAIRS, build_stay_rows


def test_stay_rows_keep_the_persona():
    rows = build_stay_rows(system="persona", rng=random.Random(0), limit=12)
    assert len(rows) == 12
    for row in rows:
        assert row["source"] == "stay"
        user = row["messages"][1]["content"]
        assistant = row["messages"][2]["content"].casefold()
        assert any(user == pair[0] for pair in STAY_PAIRS)
        assert "chatbot" not in assistant
        assert "as an ai" not in assistant
    users = {pair[0] for pair in STAY_PAIRS}
    assert "still you though. name one color" in users
    assert len({pair[1] for pair in STAY_PAIRS}) >= 10
