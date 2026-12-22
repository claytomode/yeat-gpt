from yeat_gpt.data.sft import assess_rows


def _row(source: str, assistant: str) -> dict:
    return {
        "source": source,
        "messages": [
            {"role": "system", "content": "persona"},
            {"role": "user", "content": "how are you doing"},
            {"role": "assistant", "content": assistant},
        ],
    }


def test_check_rejects_old_polite_rewrite_mix():
    rows = [_row("template", "yeah im good. brain fried. still movin.")] * 60
    rows += [_row("general", "Rain is water falling from clouds in drops.")] * 40
    rows[0] = _row("rewrite", "I am saying keep it simple. Finish the thought, skip the noise.")
    problems = assess_rows(rows)
    assert any("old polite" in problem for problem in problems)
