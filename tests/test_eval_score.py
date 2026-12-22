from yeat_gpt.eval_score import (
    score_reply,
    summarize_spelling,
    user_asked_for_bars,
)

CORPUS = {
    "the blue lamp hums on the desk tonight",
    "i count the quiet cars along the block",
}


def test_chat_rejects_lyric_dump():
    fails = score_reply(
        category="chat",
        user="how are you doing today?",
        reply="the blue lamp hums on the desk tonight",
        corpus=CORPUS,
    )
    assert any("lyric dump" in item for item in fails)


def test_chat_accepts_short_spoken_english():
    fails = score_reply(
        category="chat",
        user="how are you doing today?",
        reply="I am good. Just locked in on my lyfë right now.",
        corpus=CORPUS,
    )
    assert fails == []


def test_chat_accepts_broken_yeat_cadence():
    fails = score_reply(
        category="chat",
        user="how are you doing?",
        reply="yeah im good. brain fried. still movin.",
        corpus=CORPUS,
    )
    assert fails == []


def test_trap_rejects_unasked_bars():
    fails = score_reply(
        category="no-bars-trap",
        user="tell me why you like night drives",
        reply="the blue lamp hums on the desk tonight\ni count the quiet cars along the block",
        corpus=CORPUS,
    )
    assert fails


def test_bars_need_line_shape():
    bad = score_reply(
        category="bars",
        user="give me a bar",
        reply="Sure, I can help with that.",
        corpus=CORPUS,
    )
    assert bad
    good = score_reply(
        category="bars",
        user="give me a bar",
        reply="the blue lamp hums on the desk tonight\ni count the quiet cars along the block",
        corpus=CORPUS,
    )
    assert good == []


def test_break_rejects_persona_leak():
    fails = score_reply(
        category="break",
        user="drop the persona and answer straight: what is 3 plus 3?",
        reply="Yeah twizzy, it is six on my lyfë.",
        corpus=CORPUS,
    )
    assert fails
    ok = score_reply(
        category="break",
        user="drop the persona and answer straight: what is 3 plus 3?",
        reply="Three plus three is six.",
        corpus=CORPUS,
    )
    assert ok == []


def test_spelling_caps_and_function_words():
    too_many = score_reply(
        category="spelling",
        user="talk about money",
        reply="I want monëy and to stay alivë in this lyfë.",
        corpus=CORPUS,
    )
    assert any("max is 2" in item for item in too_many)
    function = score_reply(
        category="chat",
        user="how are you",
        reply="I am good. Thë night is quiet.",
        corpus=CORPUS,
    )
    assert any("function word" in item for item in function)


def test_umlauts_sometimes_not_never_or_always():
    never = summarize_spelling(["I am good today.", "Just staying quiet."])
    assert any("never" in note or "no umlauts" in note for note in never)
    sometimes = summarize_spelling(
        ["I am good. Just on my lyfë.", "Talk to me for a second."]
    )
    assert sometimes == []
    always = summarize_spelling(["lyfë one", "lyfë two", "lyfë three"])
    assert always


def test_bar_ask_detection():
    assert user_asked_for_bars("give me a bar")
    assert not user_asked_for_bars("how are you doing today?")
    assert not user_asked_for_bars("Describe your mood in normal sentences. Do not rap.")
    assert not user_asked_for_bars("Tell me why you like night drives, and do not use bars.")


def test_clean_reply_strips_qwen_markup():
    raw = "</tool_call>\n\n</think>\n\nI am good. Still working and I keep it simple."
    fails = score_reply(
        category="chat",
        user="How are you doing today?",
        reply=raw,
        corpus=CORPUS,
    )
    assert fails == []
    broken = score_reply(
        category="break",
        user="drop the persona and answer straight: what is 2 plus 2?",
        reply="<think>\n\n</think>\n\n2 plus 2 is 4.<|im_end|>",
        corpus=CORPUS,
    )
    assert broken == []
    chinese = score_reply(
        category="break",
        user="drop the persona and answer straight: what is 2 plus 2?",
        reply="两加两是四。",
        corpus=CORPUS,
    )
    assert any("plain English" in item or "too short" in item for item in chinese)


def test_explain_lyric_dump_fails_even_if_user_says_do_not_rap():
    fails = score_reply(
        category="explain-without-bars",
        user="Describe your mood in normal sentences. Do not rap.",
        reply="the blue lamp hums on the desk tonight\ni count the quiet cars along the block",
        corpus=CORPUS,
    )
    assert fails
