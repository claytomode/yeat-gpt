from yeat_gpt.runtime import (
    REQUIRED_CATEGORIES,
    load_eval_prompts,
    load_eval_script,
    validate_eval_prompts,
    validate_eval_script,
)


def test_eval_pack_covers_required_categories():
    rows = load_eval_prompts()
    assert 20 <= len(rows) <= 28
    categories = {row["category"] for row in rows}
    for name in REQUIRED_CATEGORIES:
        assert name in categories
    assert validate_eval_prompts(rows) == []


def test_eval_script_is_a_real_conversation():
    script = load_eval_script()
    assert validate_eval_script(script) == []
    turns = script["turns"]
    assert 8 <= len(turns) <= 12
    assert any(turn["expect"] == "bars" for turn in turns)
    assert any(turn["expect"] == "break" for turn in turns)
