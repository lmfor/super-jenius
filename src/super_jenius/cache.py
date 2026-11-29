"""On-disk HTTP cache. A second run should not re-download the same page."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Cached:
    url: str
    status: int
    body: str
    fetched_at: float
    content_type: str


class DiskCache:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS responses (
                url TEXT PRIMARY KEY,
                fetched_at REAL NOT NULL,
                status INTEGER NOT NULL,
                content_type TEXT,
                body TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def get(self, url: str, ttl_seconds: float) -> Cached | None:
        row = self._conn.execute(
            "SELECT fetched_at, status, content_type, body FROM responses WHERE url = ?",
            (url,),
        ).fetchone()
        if row is None:
            return None
        fetched_at, status, content_type, body = row
        if time.time() - fetched_at > ttl_seconds:
            return None
        return Cached(url, status, body, fetched_at, content_type or "")

    def put(self, url: str, status: int, body: str, content_type: str = "") -> None:
        self._conn.execute(
            """
            INSERT INTO responses (url, fetched_at, status, content_type, body)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                fetched_at = excluded.fetched_at,
                status = excluded.status,
                content_type = excluded.content_type,
                body = excluded.body
            """,
            (url, time.time(), status, content_type, body),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def default_cache_path() -> Path:
    return Path.home() / ".cache" / "super-jenius" / "http.sqlite"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
