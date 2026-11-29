"""One webhook. Slack incoming webhooks, ntfy, and a Telegram relay all take a POST."""

from __future__ import annotations

import httpx


def notify(url: str | None, payload: dict) -> str | None:
    if not url:
        return None
    try:
        response = httpx.post(url, json=payload, timeout=15)
    except httpx.HTTPError as exc:
        return f"webhook failed: {exc}"
    if response.status_code >= 400:
        return f"webhook HTTP {response.status_code}"
    return None
