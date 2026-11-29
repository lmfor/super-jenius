"""Web search for the hole that is still empty.

DuckDuckGo's html results need no key. Serper, Brave, SerpAPI, and Google
CSE take over when their key is set. Snippets are evidence. LinkedIn pages
are not fetched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlencode, urlparse

from bs4 import BeautifulSoup

from super_jenius.net import Http
from super_jenius.settings import Settings
from super_jenius.sleuth.models import SourceEvent

BLOCKED_HOSTS = {
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "twitter.com",
    "x.com",
    "wikipedia.org",
    "reddit.com",
    "yelp.com",
    "bbb.org",
    "nerdwallet.com",
    "forbes.com",
    "bankrate.com",
    "investopedia.com",
    "duckduckgo.com",
    "bing.com",
    "google.com",
    "yahoo.com",
    "pinterest.com",
    "tiktok.com",
    "indeed.com",
    "glassdoor.com",
}


@dataclass
class Hit:
    title: str
    url: str
    snippet: str


def unwrap_duckduckgo(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    values = parse_qs(parsed.query)
    if "uddg" in values:
        return unquote(values["uddg"][0])
    return href


def parse_duckduckgo(html: str) -> list[Hit]:
    soup = BeautifulSoup(html, "lxml")
    hits: list[Hit] = []
    seen: set[str] = set()
    for anchor in soup.select("a.result__a"):
        href = anchor.get("href") or ""
        url = unwrap_duckduckgo(href)
        if not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        title = anchor.get_text(" ", strip=True)
        parent = anchor.find_parent(class_=re.compile("result"))
        snippet = ""
        if parent is not None:
            node = parent.select_one("a.result__snippet")
            if node is not None:
                snippet = node.get_text(" ", strip=True)
        hits.append(Hit(title=title, url=url, snippet=snippet))
    return hits


def host_blocked(url: str) -> bool:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return any(host == blocked or host.endswith("." + blocked) for blocked in BLOCKED_HOSTS)


async def search(http: Http, settings: Settings, query: str, *, limit: int = 6) -> tuple[list[Hit], SourceEvent]:
    backend = settings.search_backend()
    event = SourceEvent(source=backend, calls=1)
    try:
        if backend == "serper":
            hits, error = await _serper(http, settings.serper_api_key or "", query, limit)
        elif backend == "brave":
            hits, error = await _brave(http, settings.brave_api_key or "", query, limit)
        elif backend == "serpapi":
            hits, error = await _serpapi(http, settings.serpapi_api_key or "", query, limit)
        elif backend == "google_cse":
            hits, error = await _cse(http, settings.google_cse_key or "", settings.google_cse_cx or "", query, limit)
        else:
            hits, error = await _duckduckgo(http, query, limit)
    except Exception as exc:  # a search engine should never kill the run
        event.error = f"{type(exc).__name__}: {exc}"
        return [], event
    if error:
        event.error = error
        return [], event
    if hits:
        event.partials = 1
    return hits[:limit], event


async def _duckduckgo(http: Http, query: str, limit: int) -> tuple[list[Hit], str | None]:
    url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
    # DDG is a shared host. The per-host gate already spaces these out.
    fetched = await http.get(url, respect_robots=False, ttl=60 * 60 * 12)
    if "anomaly-modal" in fetched.body or "bots use DuckDuckGo" in fetched.body or fetched.status == 202:
        return [], "DuckDuckGo asked for a human check (captcha). Add SERPER_API_KEY or BRAVE_API_KEY."
    if fetched.status == 403 or (fetched.error and "403" in (fetched.error or "")):
        return [], "DuckDuckGo html search returned 403. Add SERPER_API_KEY or BRAVE_API_KEY."
    if fetched.error and not fetched.body:
        return [], fetched.error
    hits = parse_duckduckgo(fetched.body)
    if not hits:
        return [], "DuckDuckGo returned no parseable results."
    return hits[:limit], None


async def _serper(http: Http, key: str, query: str, limit: int) -> tuple[list[Hit], str | None]:
    import json

    import httpx

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": key, "Content-Type": "application/json"},
            json={"q": query, "num": limit},
        )
    if response.status_code >= 400:
        return [], f"Serper HTTP {response.status_code}"
    data = response.json()
    hits = [
        Hit(title=item.get("title", ""), url=item.get("link", ""), snippet=item.get("snippet", ""))
        for item in data.get("organic", [])
        if item.get("link")
    ]
    return hits, None


async def _brave(http: Http, key: str, query: str, limit: int) -> tuple[list[Hit], str | None]:
    import httpx

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"X-Subscription-Token": key, "Accept": "application/json"},
            params={"q": query, "count": limit},
        )
    if response.status_code >= 400:
        return [], f"Brave HTTP {response.status_code}"
    data = response.json()
    web = data.get("web", {}).get("results", [])
    hits = [
        Hit(title=item.get("title", ""), url=item.get("url", ""), snippet=item.get("description", ""))
        for item in web
        if item.get("url")
    ]
    return hits, None


async def _serpapi(http: Http, key: str, query: str, limit: int) -> tuple[list[Hit], str | None]:
    import httpx

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://serpapi.com/search.json",
            params={"engine": "google", "q": query, "api_key": key, "num": limit},
        )
    if response.status_code >= 400:
        return [], f"SerpAPI HTTP {response.status_code}"
    data = response.json()
    hits = [
        Hit(title=item.get("title", ""), url=item.get("link", ""), snippet=item.get("snippet", ""))
        for item in data.get("organic_results", [])
        if item.get("link")
    ]
    return hits, None


async def _cse(http: Http, key: str, cx: str, query: str, limit: int) -> tuple[list[Hit], str | None]:
    import httpx

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://www.googleapis.com/customsearch/v1",
            params={"key": key, "cx": cx, "q": query, "num": min(limit, 10)},
        )
    if response.status_code >= 400:
        return [], f"Google CSE HTTP {response.status_code}"
    data = response.json()
    hits = [
        Hit(title=item.get("title", ""), url=item.get("link", ""), snippet=item.get("snippet", ""))
        for item in data.get("items", [])
        if item.get("link")
    ]
    return hits, None


NO_SEARCH_KEY_MESSAGE = (
    "No search key. Run `sleuth keys` and add SERPER_API_KEY (free tier at serper.dev)."
)


def discovery_queries(phrases: list[str], states: list[str] | None = None) -> list[str]:
    phrase = phrases[0] if phrases else "mortgage protection"
    place = _state_query(states or [])
    return [
        f'"{phrase}" "independent" "life insurance" agency{place}',
        f'"{phrase}" (specialize OR specialty) "life insurance" agency{place}',
    ]


def _state_query(states: list[str]) -> str:
    if not states:
        return ""
    from super_jenius.sleuth.extract import _STATE_NAMES

    names = {code: name.title() for name, code in _STATE_NAMES.items()}
    words = []
    for code in states:
        code = code.strip().upper()
        if not code:
            continue
        words.append(names.get(code, code))
    if not words:
        return ""
    if len(words) == 1:
        return f" {words[0]}"
    return " " + " OR ".join(words)


def hunt_needs_search_key(settings: Settings, leads: list) -> bool:
    """True when hunt found nothing and the only engine available is DuckDuckGo."""
    if leads:
        return False
    return settings.search_backend() == "duckduckgo"
