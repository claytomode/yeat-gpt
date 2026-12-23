"""Web search tool. Uses Google Custom Search when keys exist, else DuckDuckGo."""

from __future__ import annotations

import os
import re
from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

import httpx

_RESULT = re.compile(
    r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
    r'class="result__snippet"[^>]*>(.*?)</(?:a|td|div)',
    re.IGNORECASE | re.DOTALL,
)
_TAG = re.compile(r"<[^>]+>")
_SEARCH_VERB = re.compile(r"\b(search|google|look up|look it up)\b", re.IGNORECASE)
_EXTERNAL = re.compile(
    r"\b(album|tour|concert|released|release date|born|net worth|news|"
    r"wikipedia|billboard|chart|latest)\b",
    re.IGNORECASE,
)
_QUESTION = re.compile(
    r"^(who|what|when|where|which|did|is|was|are|whats|what's)\b",
    re.IGNORECASE,
)


def wants_web_search(user: str) -> bool:
    text = (user or "").strip()
    if not text:
        return False
    if _SEARCH_VERB.search(text):
        return True
    asks = text.endswith("?") or bool(_QUESTION.search(text))
    return asks and bool(_EXTERNAL.search(text))


def _clean(text: str) -> str:
    return " ".join(unescape(_TAG.sub(" ", text)).split())


def _unwrap(href: str) -> str:
    parsed = urlparse(href)
    qs = parse_qs(parsed.query)
    if "uddg" in qs:
        return unquote(qs["uddg"][0])
    return href


def parse_duckduckgo(html: str, *, limit: int = 3) -> list[dict]:
    hits: list[dict] = []
    for href, title, snippet in _RESULT.findall(html):
        item = {
            "title": _clean(title),
            "url": _unwrap(href),
            "snippet": _clean(snippet),
        }
        if item["title"] and item["url"].startswith("http"):
            hits.append(item)
        if len(hits) >= limit:
            break
    return hits


def _google(query: str, *, limit: int) -> list[dict]:
    key = os.environ.get("GOOGLE_API_KEY", "").strip()
    cse = os.environ.get("GOOGLE_CSE_ID", "").strip()
    if not key or not cse:
        return []
    response = httpx.get(
        "https://www.googleapis.com/customsearch/v1",
        params={"key": key, "cx": cse, "q": query, "num": limit},
        timeout=12,
    )
    response.raise_for_status()
    hits = []
    for item in response.json().get("items") or []:
        hits.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("link") or ""),
                "snippet": str(item.get("snippet") or ""),
            }
        )
    return hits[:limit]


def _duckduckgo(query: str, *, limit: int) -> list[dict]:
    response = httpx.get(
        "https://html.duckduckgo.com/html/",
        params={"q": query},
        headers={"User-Agent": "YeatGPT/0.3 (character simulation; local search tool)"},
        timeout=12,
        follow_redirects=True,
    )
    response.raise_for_status()
    return parse_duckduckgo(response.text, limit=limit)


def web_search(query: str, *, limit: int = 3) -> list[dict]:
    text = " ".join((query or "").split())[:180]
    if not text:
        return []
    try:
        hits = _google(text, limit=limit)
        if hits:
            return hits
        return _duckduckgo(text, limit=limit)
    except (httpx.HTTPError, ValueError, KeyError):
        return []


def search_prompt(hits: list[dict]) -> str:
    if not hits:
        return ""
    lines = []
    for hit in hits:
        lines.append(f"- {hit['title']}: {hit['snippet']}")
    return (
        "Search notes. Use them only if they help answer. Stay in voice. "
        "Do not paste links or talk like a search page.\n" + "\n".join(lines)
    )
