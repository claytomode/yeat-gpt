from yeat_gpt.train.infer import latin_share


def test_latin_share_flags_a_non_english_reply():
    assert latin_share("i told my phone to shut up") == 1.0
    assert latin_share("alivë and monëy") == 1.0
    assert latin_share("トラックで歌う") < 0.5
