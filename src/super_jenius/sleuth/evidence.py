"""Pull the exact sentence that mentions the phrase, plus the page URL.

Frank's spreadsheet column is the quote, not a summary of the quote.
"""

from __future__ import annotations

import re

from super_jenius.sleuth.models import Evidence
from super_jenius.sleuth.qualify import PageText


def _chunks(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if len(paragraphs) <= 1:
        paragraphs = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
    return paragraphs


def _trim(quote: str, phrase: str, limit: int = 420) -> str:
    quote = re.sub(r"\s+", " ", quote).strip()
    if len(quote) <= limit:
        return quote
    index = quote.lower().find(phrase.lower())
    if index < 0:
        return quote[: limit - 1].rstrip() + "…"
    start = max(0, index - 160)
    end = min(len(quote), index + len(phrase) + 200)
    piece = quote[start:end].strip()
    if start > 0:
        piece = "…" + piece
    if end < len(quote):
        piece = piece + "…"
    return piece


def extract_evidence(pages: list[PageText], phrases: list[str], per_page: int = 3) -> list[Evidence]:
    found: list[Evidence] = []
    seen: set[tuple[str, str]] = set()
    for page in pages:
        kept = 0
        for chunk in _chunks(page.text):
            lower = chunk.lower()
            hit = next((phrase for phrase in phrases if phrase.lower() in lower), None)
            if hit is None:
                continue
            quote = _trim(chunk, hit)
            if len(quote) < 25:
                continue
            key = (page.url, quote.lower())
            if key in seen:
                continue
            seen.add(key)
            found.append(Evidence(phrase=hit, quote=quote, url=page.url))
            kept += 1
            if kept >= per_page:
                break
    return found
