import json
from pathlib import Path

from yeat_gpt.lyrics import lookup_bars, search_lyrics
from yeat_gpt.search import parse_duckduckgo, wants_web_search
from yeat_gpt.server import ChatApp
from yeat_gpt.vector import LyricVectors

SONGS = [
    {
        "title": "Desk Lamp",
        "text": "\n".join(
            [
                "the blue lamp hums on the desk tonight",
                "I count the quiet cars along the block",
                "a paper cup is warm inside my hand",
                "i can't decide if the lamp stays on",
                "couldn't decide on the Perc or the X",
            ]
        ),
    },
    {
        "title": "Night Drive",
        "text": "\n".join(
            [
                "quiet night on the dark road",
                "nobody talking in the passenger seat",
                "city lights low behind the glass",
            ]
        ),
    },
]


def test_vector_store_finds_a_topical_line():
    hits = LyricVectors(SONGS).search("quiet night road", limit=2)
    assert hits
    assert "quiet night" in hits[0]["line"]
    bars = lookup_bars("drop some lines about a quiet night", songs=SONGS)
    assert bars
    assert "quiet night" in bars


def test_direct_lyric_search_beats_a_loose_match():
    hits = search_lyrics("couldn't decide", songs=SONGS)
    assert hits
    assert hits[0]["how"] == "direct"
    assert "Perc" in hits[0]["line"]


def test_web_search_only_for_factual_asks():
    assert wants_web_search("what's the latest yeat album")
    assert wants_web_search("google yeat tour dates")
    assert not wants_web_search("how are you doing")
    assert not wants_web_search("i can't decide")
    html = """
    <a class="result__a" href="https://example.com/yeat">Yeat album</a>
    <a class="result__snippet">A short public snippet.</a>
    """
    parsed = parse_duckduckgo(html)
    assert parsed[0]["title"] == "Yeat album"
    assert parsed[0]["url"] == "https://example.com/yeat"


def test_chat_app_returns_catalog_lines_without_a_model(tmp_path: Path):
    app = ChatApp(backend=None, songs=SONGS)
    result = app.reply("s1", "i can't decide")
    assert result["source"] == "lyrics"
    assert "Perc" in result["reply"] or "decide" in result["reply"].casefold()
    try:
        app.reply("s1", "how are you doing")
    except RuntimeError as exc:
        assert "model backend" in str(exc)
    else:
        raise AssertionError("chat should need a model")


def test_catalog_file_still_supports_decide_search():
    catalog = Path("data/processed/catalog.json")
    if not catalog.is_file():
        return
    songs = json.loads(catalog.read_text(encoding="utf-8"))
    hits = search_lyrics("i can't decide", songs=songs, limit=5)
    blob = " ".join(hit["line"] for hit in hits).casefold()
    assert "perc" in blob
    quiet = lookup_bars("drop some lines about a quiet night", songs=songs)
    assert quiet
    assert "quiet" in quiet.casefold()
