"""Fetch the pages a human would open: home, about, team, contact, and the niche page."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from super_jenius.net import Http
from super_jenius.sleuth.extract import (
    _EMAIL,
    _PHONE,
    classify_email,
    emails_from_jsonld,
    names_from_jsonld,
    names_from_text,
    normalize_phone,
    parse_jsonld,
)
from super_jenius.sleuth.extract import ParsedPage

_INTERESTING = re.compile(
    r"about|team|staff|contact|founder|our-story|privacy|mortgage|who-we|leadership|owner|agent",
    re.I,
)
_SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip", ".css", ".js", ".svg")
_GUESSES = (
    "/mortgage-protection",
    "/life",
    "/services",
    "/about",
    "/about-us",
    "/contact",
    "/contact-us",
    "/team",
    "/our-team",
)


def same_site(url: str, root: str) -> bool:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    root_host = urlparse(root).netloc.lower().removeprefix("www.")
    return host == root_host


def html_to_text(html: str) -> tuple[str, str, str, BeautifulSoup]:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    headings = " ".join(node.get_text(" ", strip=True) for node in soup.find_all(["h1", "h2", "h3"]))
    lines = [line.strip() for line in soup.get_text("\n").splitlines()]
    text = "\n".join(line for line in lines if line)
    return title, headings, text, soup


def links_from(soup: BeautifulSoup, page_url: str) -> list[str]:
    found: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absolute = urljoin(page_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        path = parsed.path.lower()
        if path.endswith(_SKIP_EXT):
            continue
        label = f"{absolute} {anchor.get_text(' ', strip=True)}"
        if _INTERESTING.search(label):
            found.append(absolute.split("#")[0])
    return found


def parse_page(url: str, status: int, html: str) -> ParsedPage:
    title, headings, text, soup = html_to_text(html)
    emails: list[str] = []
    for href in soup.find_all("a", href=True):
        href_value = href["href"]
        if href_value.lower().startswith("mailto:"):
            emails.append(href_value.split(":", 1)[1].split("?")[0])
    emails.extend(_EMAIL.findall(text))
    phones: list[str] = []
    for href in soup.find_all("a", href=True):
        if href["href"].lower().startswith("tel:"):
            phones.append(href["href"].split(":", 1)[1])
    phones.extend(_PHONE.findall(text))
    people: list[tuple[str, str]] = []
    for name, _confidence, note in names_from_text(f"{title}\n{headings}\n{text}"):
        people.append((name, note))
    for blob in parse_jsonld(html):
        emails.extend(emails_from_jsonld(blob))
        for name, _confidence, note, email, phone in names_from_jsonld(blob):
            people.append((name, note))
            if email:
                emails.append(email)
            if phone:
                phones.append(phone)
    clean_emails = []
    seen_emails: set[str] = set()
    for email in emails:
        kind = classify_email(email)
        if kind is None:
            continue
        lowered = email.strip().lower()
        if lowered in seen_emails:
            continue
        seen_emails.add(lowered)
        clean_emails.append(lowered)
    clean_phones = []
    seen_phones: set[str] = set()
    for raw in phones:
        phone = normalize_phone(raw)
        if phone and phone not in seen_phones:
            seen_phones.add(phone)
            clean_phones.append(phone)
    npns = []
    for match in re.finditer(r"\bNPN[:\s#]*(\d{6,10})\b", text, re.I):
        if match.group(1) not in npns:
            npns.append(match.group(1))
    return ParsedPage(
        url=url,
        status=status,
        title=title,
        headings=headings,
        text=text,
        emails=clean_emails,
        phones=clean_phones,
        npns=npns,
        people=people,
    )


async def crawl_site(http: Http, website: str, *, max_pages: int = 5) -> tuple[list[ParsedPage], str | None]:
    start = normalize_website(website)
    first = await http.get(start)
    if first.error and not first.body:
        return [], first.error
    if first.status >= 400:
        return [], first.error or f"HTTP {first.status}"
    page = parse_page(first.url or start, first.status, first.body)
    pages = [page]
    queue: list[str] = []
    seen = {_norm(page.url), _norm(start)}
    soup = BeautifulSoup(first.body, "lxml")
    linked: list[str] = []
    for link in links_from(soup, page.url or start):
        if same_site(link, start) and _norm(link) not in seen:
            seen.add(_norm(link))
            linked.append(link)
    origin = f"{urlparse(start).scheme}://{urlparse(start).netloc}"
    guesses: list[str] = []
    for guess in _GUESSES:
        absolute = origin + guess
        if _norm(absolute) not in seen:
            seen.add(_norm(absolute))
            guesses.append(absolute)
    # The niche page matters more than a generic /team once the homepage is in.
    def _rank(url: str) -> tuple[int, str]:
        lower = url.lower()
        if "mortgage" in lower:
            return (0, lower)
        if lower.rstrip("/").endswith("/life") or "/life/" in lower or "/services" in lower:
            return (1, lower)
        if any(part in lower for part in ("about", "founder", "owner", "team", "contact")):
            return (2, lower)
        return (3, lower)

    queue = sorted(linked + guesses, key=_rank)
    for link in queue:
        if len(pages) >= max_pages:
            break
        fetched = await http.get(link)
        if fetched.error or fetched.status >= 400 or not fetched.body:
            continue
        parsed = parse_page(fetched.url or link, fetched.status, fetched.body)
        if len(parsed.text) < 40:
            continue
        pages.append(parsed)
    return pages, None


def normalize_website(website: str) -> str:
    website = website.strip()
    if not website:
        return website
    if not website.startswith(("http://", "https://")):
        website = "https://" + website
    return website


def _norm(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "/"
    host = parsed.netloc.lower().removeprefix("www.")
    return f"{host}{path}".lower()
