"""HTTP with a per-host delay, a shared cap, robots.txt, and the disk cache.

robots.txt is honored for the SuperJenius user agent. A 403 is retried once
with a browser-like agent that still names SuperJenius. Disallowed paths are
not fetched on that retry.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from super_jenius.cache import DiskCache

USER_AGENT = "SuperJenius/0.1 (+https://github.com/lmfor/super-jenius)"
BROWSER_AGENT = (
    "Mozilla/5.0 (compatible; SuperJenius/0.1; +https://github.com/lmfor/super-jenius) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


@dataclass
class Fetch:
    url: str
    status: int
    body: str
    content_type: str = ""
    error: str | None = None
    from_cache: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None and 200 <= self.status < 400 and bool(self.body)


class HostGate:
    def __init__(self, delay: float):
        self.delay = delay
        self._locks: dict[str, asyncio.Lock] = {}
        self._next: dict[str, float] = {}

    async def wait(self, host: str) -> None:
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            nxt = self._next.get(host, 0.0)
            if now < nxt:
                await asyncio.sleep(nxt - now)
            self._next[host] = time.monotonic() + self.delay


class Http:
    def __init__(
        self,
        cache: DiskCache | None,
        *,
        delay: float = 0.8,
        concurrency: int = 5,
        timeout: float = 18.0,
    ):
        self.cache = cache
        self.gate = HostGate(delay)
        self.sem = asyncio.Semaphore(concurrency)
        self.timeout = timeout
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        self._robots: dict[str, RobotFileParser | None] = {}
        self._robots_lock = asyncio.Lock()

    async def close(self) -> None:
        await self.client.aclose()

    async def get(
        self,
        url: str,
        *,
        respect_robots: bool = True,
        ttl: float = 60 * 60 * 24 * 3,
        accept: str | None = None,
    ) -> Fetch:
        if self.cache is not None:
            cached = self.cache.get(url, ttl)
            if cached is not None:
                return Fetch(url, cached.status, cached.body, cached.content_type, from_cache=True)
        if respect_robots and not await self.allowed(url):
            return Fetch(url, 0, "", error="robots.txt disallows this URL")
        async with self.sem:
            host = urlparse(url).netloc
            await self.gate.wait(host)
            try:
                response = await self.client.get(url, headers={"Accept": accept} if accept else None)
            except httpx.HTTPError as exc:
                return Fetch(url, 0, "", error=f"{type(exc).__name__}: {exc}")
            if response.status_code in {403, 429, 503}:
                await self.gate.wait(host)
                try:
                    response = await self.client.get(url, headers={"User-Agent": BROWSER_AGENT})
                except httpx.HTTPError as exc:
                    return Fetch(url, 0, "", error=f"{type(exc).__name__}: {exc}")
            body = response.text
            content_type = response.headers.get("content-type", "")
            captcha = "anomaly-modal" in body or "bots use DuckDuckGo" in body
            if self.cache is not None and response.status_code < 400 and not captcha:
                self.cache.put(url, response.status_code, body, content_type)
            error = None
            if response.status_code >= 400:
                error = f"HTTP {response.status_code}"
            final_url = str(response.url)
            return Fetch(final_url, response.status_code, body, content_type, error=error)

    async def allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return False
        origin = f"{parsed.scheme}://{parsed.netloc}"
        parser = await self._robot_parser(origin)
        if parser is None:
            return True
        try:
            return parser.can_fetch(USER_AGENT, url)
        except Exception:
            return True

    async def _robot_parser(self, origin: str) -> RobotFileParser | None:
        async with self._robots_lock:
            if origin in self._robots:
                return self._robots[origin]
        robots_url = urljoin(origin, "/robots.txt")
        try:
            async with self.sem:
                await self.gate.wait(urlparse(origin).netloc)
                response = await self.client.get(robots_url)
            if response.status_code >= 400:
                parser = None
            else:
                parser = RobotFileParser()
                parser.parse(response.text.splitlines())
        except httpx.HTTPError:
            parser = None
        async with self._robots_lock:
            self._robots[origin] = parser
        return parser
