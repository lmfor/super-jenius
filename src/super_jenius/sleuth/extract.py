"""Read a page the way a careful person would: names, mailtos, phones, headcount.

Guessed emails are not extracted here. Those live in emailwork, and they stay
candidates until a page or a verifier confirms them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from super_jenius.sleuth.models import FieldStatus, FieldValue

_EMAIL = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
_PHONE = re.compile(
    r"(?:\+?1[\s.\-]?)?(?:\(?\d{3}\)?[\s.\-]?)\d{3}[\s.\-]?\d{4}"
)
_NPN = re.compile(r"\bNPN[:\s#]*(\d{6,10})\b", re.I)
# The number in "W-2 employees" is the tax form, not a headcount. The lookbehind
# keeps the hyphen (and a glued letter) from counting as a word boundary.
_HEADCOUNT = re.compile(
    r"\b(?:team|staff|office)\s+of\s+(?P<n1>\d{1,4})\b"
    r"|(?<![\w-])(?P<n2>\d{1,4})\s+(?:employees|people on (?:the |our )?team|person team)\b",
    re.I,
)
# Product copy talks about the reader's payroll ("your business has at least 10
# employees", "how many W-2 workers"). That is not this agency's headcount.
_NOT_OUR_HEADCOUNT = re.compile(
    r"\b(?:your business|do you have|if you have|how many|at least|1099|workers do you|w-?\s*2)\b",
    re.I,
)
_SOLO = re.compile(
    r"\b(?:i am the only|i'm the only|one-person (?:shop|agency)|just me|solo agent|the only agent (?:here|on the team|at this))\b",
    re.I,
)

_PLACEHOLDER_LOCAL = {
    "you",
    "yourname",
    "name",
    "firstname",
    "first.last",
    "lastname",
    "user",
    "test",
    "email",
    "spouse",
    "example",
    "someone",
    "john",
    "jane",
    "doe",
}
# Template licensing pages ("123 Insurance Ave, Dallas, TX", a 555 number) are
# not the agency's city. Using them as a location hint attaches the wrong license.
_PLACEHOLDER_NEAR = re.compile(
    r"\b123\s+insurance\b|\b555[\s.\-]*01|\b12345678\b",
    re.I,
)
_PLACEHOLDER_DOMAIN = {
    "example.com",
    "email.com",
    "domain.com",
    "test.com",
    "yourdomain.com",
    "company.com",
    "sentry.io",
    "wixpress.com",
    "schema.org",
}
_COMPANY_LOCAL = {
    "info",
    "contact",
    "hello",
    "support",
    "admin",
    "office",
    "sales",
    "team",
    "inquiries",
    "inquiry",
    "noreply",
    "no-reply",
    "service",
    "customerservice",
    "legal",
    "privacy",
    "compliance",
    "careers",
    "jobs",
    "hr",
    "billing",
    "media",
    "press",
    "webmaster",
    "marketing",
}

# First name, optional middle initial with a period, then a last name.
# A third capitalized word is left alone so "Roy Bryant Roy is" does not become three names.
_NAME = r"([A-Z][a-z]+(?:-[A-Z][a-z]+)?(?:\s+[A-Z]\.)?(?:\s+[A-Z][a-z]+(?:-[A-Z][a-z]+)?){1})"
_TITLE = r"(?:owner|co-founder|cofounder|founder|ceo|president|agency director|principal|managing director)"
_NAME_PATTERNS = [
    re.compile(rf"\b{_NAME},?\s+(?:is\s+)?(?:the\s+)?{_TITLE}\b"),
    re.compile(rf"\b{_NAME}\s*[/|,–—-]\s*{_TITLE}\b", re.I),
    re.compile(rf"\b(?:meet|founded by)\s+{_NAME}\b", re.I),
    re.compile(rf"\b{_TITLE}\s*[:/|\-–—]\s*{_NAME}\b", re.I),
    re.compile(rf"\b{_NAME}\s+{_TITLE}\b", re.I),
]
_AFTER_FOUNDER = re.compile(
    rf"\bmeet the founder\b.{{0,80}}?{_NAME}",
    re.I | re.S,
)

# Tokens that show up in carrier lists and get mistaken for a person's name.
_BRAND_TOKENS = {
    "metlife",
    "nationwide",
    "sbli",
    "aig",
    "transamerica",
    "allstate",
    "prudential",
    "primerica",
    "foresters",
    "ethos",
    "securian",
    "americo",
    "assurity",
    "sagicor",
    "omaha",
    "banner",
    "pacific",
    "lincoln",
    "protective",
    "hancock",
    "globe",
    "farmers",
    "statefarm",
}


_STOP = {
    "insurance",
    "agency",
    "life",
    "mortgage",
    "protection",
    "independent",
    "contact",
    "about",
    "home",
    "quote",
    "the",
    "our",
    "your",
    "free",
    "get",
    "services",
    "financial",
    "group",
    "team",
    "licensed",
    "agent",
    "director",
    "founder",
    "owner",
    "ceo",
    "president",
    "meet",
    "senior",
    "family",
    "national",
    "american",
    "mutual",
    "trust",
    "state",
    "farm",
    "farmers",
    "inc",
    "llc",
    "company",
    "broker",
    "brokers",
}


@dataclass
class ParsedPage:
    url: str
    status: int
    title: str
    headings: str
    text: str
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    npns: list[str] = field(default_factory=list)
    people: list[tuple[str, str]] = field(default_factory=list)


def normalize_phone(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return None
    if digits[0] in "01" or digits[3] in "01":
        return None
    if digits[:3] in {"000", "111", "999"}:
        return None
    if len(set(digits)) == 1:
        return None
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def classify_email(email: str) -> str | None:
    """Return 'person', 'company', or None when the address is a placeholder."""
    email = email.strip().strip(".").lower()
    if email.count("@") != 1:
        return None
    local, domain = email.split("@")
    domain = domain.removeprefix("www.")
    if domain in _PLACEHOLDER_DOMAIN or domain.endswith((".png", ".jpg", ".webp", ".gif")):
        return None
    if local in _PLACEHOLDER_LOCAL:
        return None
    if not re.fullmatch(r"[a-z0-9._%+\-]+", local):
        return None
    if local.split(".")[0] in _COMPANY_LOCAL or local in _COMPANY_LOCAL:
        return "company"
    return "person"


def _good_name(name: str) -> bool:
    tokens = [token.strip(".") for token in name.split() if token.strip(".")]
    if len(tokens) < 2:
        return False
    for token in tokens:
        if token.lower() in _STOP or token.lower() in _BRAND_TOKENS:
            return False
        if len(token) < 2 or not token[0].isupper():
            return False
    return True


def names_from_text(text: str) -> list[tuple[str, float, str]]:
    found: list[tuple[str, float, str]] = []
    seen: set[str] = set()
    for pattern in _NAME_PATTERNS:
        for match in pattern.finditer(text):
            name = " ".join(match.group(1).split())
            if not _good_name(name):
                continue
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            found.append((name, 0.75, "Title sits next to the name on the page."))
    for match in _AFTER_FOUNDER.finditer(text):
        name = " ".join(match.group(1).split())
        if _good_name(name) and name.lower() not in seen:
            seen.add(name.lower())
            found.append((name, 0.72, "Named right after 'meet the founder'."))
    return found


def names_from_jsonld(payload) -> list[tuple[str, float, str, str | None, str | None]]:
    """Return (name, confidence, note, email, phone)."""
    found: list[tuple[str, float, str, str | None, str | None]] = []

    def walk(node, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
            return
        if not isinstance(node, dict):
            return
        types = node.get("@type", "")
        if isinstance(types, list):
            type_set = {str(item).lower() for item in types}
        else:
            type_set = {str(types).lower()}
        job = str(node.get("jobTitle") or node.get("roleName") or "")
        name = node.get("name")
        email = node.get("email")
        phone = node.get("telephone")
        if isinstance(email, str):
            email = email.removeprefix("mailto:")
        else:
            email = None
        if not isinstance(phone, str):
            phone = None
        interesting = bool(type_set & {"person"}) or bool(
            re.search(r"owner|founder|ceo|president|principal", job, re.I)
        )
        if interesting and isinstance(name, str) and _good_name(name.strip()):
            note = f"JSON-LD {job or 'Person'}."
            found.append((name.strip(), 0.82, note, email, phone))
        for key in ("founder", "employee", "employees", "member", "members", "mainEntity", "@graph"):
            if key in node:
                walk(node[key], depth + 1)

    walk(payload)
    # The loop above double-walks. Deduplicate.
    unique: list[tuple[str, float, str, str | None, str | None]] = []
    seen: set[str] = set()
    for item in found:
        if item[0].lower() in seen:
            continue
        seen.add(item[0].lower())
        unique.append(item)
    return unique


def parse_jsonld(html: str) -> list:
    blobs = []
    for match in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.I | re.S,
    ):
        raw = match.group(1).strip()
        try:
            blobs.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return blobs


def employee_estimate(text: str) -> FieldValue | None:
    for match in _HEADCOUNT.finditer(text):
        raw = match.group("n1") or match.group("n2")
        number = int(raw)
        if not 1 <= number <= 5000 or number in {1099, 401}:
            continue
        window = text[max(0, match.start() - 90) : match.start()]
        if _NOT_OUR_HEADCOUNT.search(window):
            continue
        phrase = " ".join(match.group(0).split())
        return FieldValue(
            value=str(number),
            status=FieldStatus.FOUND,
            confidence=0.7,
            source="website",
            note=f"The page says {phrase}.",
        )
    if _SOLO.search(text):
        return FieldValue(
            value="1",
            status=FieldStatus.FOUND,
            confidence=0.62,
            source="website",
            note="The page says they are the only agent, or a one-person shop.",
        )
    return None


_STATE_NAMES = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
}
_STATE_CODES = set(_STATE_NAMES.values())


def state_city_hints(text: str) -> tuple[str | None, str | None]:
    """Prefer 'Amarillo, TX' over a passing mention of another state.

    A page can say 'licensed in California' and still be based in Amarillo.
    The city-and-abbreviation pair is the location. A bare state name is used
    only when the page names exactly one.
    """
    pairs = []
    for match in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?),\s*([A-Z]{2})\b", text):
        if match.group(2) not in _STATE_CODES:
            continue
        window = text[max(0, match.start() - 120) : match.end() + 80]
        if _PLACEHOLDER_NEAR.search(window):
            continue
        pairs.append((match.group(1), match.group(2)))
    if pairs:
        return pairs[0][1], pairs[0][0]
    found: list[str] = []
    lower = text.lower()
    for name, code in _STATE_NAMES.items():
        if re.search(rf"\b{name}\b", lower) and code not in found:
            found.append(code)
    if len(found) == 1:
        return found[0], None
    return None, None


def email_matches_name(email: str, name: str) -> bool:
    """True when the local part is this person, whatever domain it is on.

    anthony@tenpointfg.com is Anthony Buck's address even though the site is
    tenpointfinancialgroup.com. The domain is not required to match the website.
    """
    local = email.split("@", 1)[0].lower()
    tokens = [token.lower() for token in re.findall(r"[A-Za-z]+", name) if len(token) > 1]
    if not tokens:
        return False
    last = tokens[-1]
    first = tokens[0]
    compact = re.sub(r"[^a-z]", "", local)
    if not compact:
        return False
    # First name alone, published next to the owner: anthony@...
    # A single initial (a@) is not enough, and "ann" does not match "Anthony".
    if compact == first:
        return True
    if last in compact and (first in compact or compact.startswith(first[0])):
        return True
    if last in compact and len(tokens) == 2:
        return True
    return False


def emails_from_jsonld(payload) -> list[str]:
    """Every email field in a JSON-LD blob, including the organization address."""
    found: list[str] = []

    def walk(node, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
            return
        if not isinstance(node, dict):
            return
        email = node.get("email")
        values = email if isinstance(email, list) else [email]
        for value in values:
            if isinstance(value, str) and value.strip():
                found.append(value.strip().removeprefix("mailto:"))
        for value in node.values():
            if isinstance(value, (dict, list)):
                walk(value, depth + 1)

    walk(payload)
    return found
