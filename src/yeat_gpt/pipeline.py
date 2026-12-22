"""One-shot local/Colab data prep. Does not train."""

from __future__ import annotations

from yeat_gpt.clean.lyrics import run_clean
from yeat_gpt.data.general import fetch_general
from yeat_gpt.data.sft import build_sft, run_check
from yeat_gpt.scrape.lrclib import run_scrape


def prepare(*, general_count: int = 800, templates: int = 700) -> dict:
    scrape_stats = run_scrape()
    clean_stats = run_clean()
    fetch_general(count=general_count)
    build_stats = build_sft(max_templates=templates)
    problems = run_check()
    if problems:
        raise RuntimeError("SFT check failed:\n" + "\n".join(problems))
    return {
        "scrape": scrape_stats,
        "clean": clean_stats,
        "build": build_stats,
    }
