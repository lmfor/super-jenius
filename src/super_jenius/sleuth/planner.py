"""Pick the next source from the hole, not from a fixed vendor list.

Missing age is not the same problem as missing email. The order changes.
"""

from __future__ import annotations

# Lower index runs first for that hole. `website` is handled before the planner
# because evidence comes from the crawl. It stays in the table so a test can
# see it, and the pipeline skips it when the crawl already ran.
FIELD_ORDER = ("owner_name", "email", "phone", "age", "employees")

SOURCE_CHAIN: dict[str, list[str]] = {
    "owner_name": ["website", "texas_license", "opencorporates", "search", "pdl", "apollo"],
    "email": ["website", "hunter", "enrichso", "fullenrich", "apollo", "pdl", "email_patterns", "search"],
    "phone": ["website", "texas_license", "google_places", "fullenrich", "apollo", "pdl", "search"],
    "age": ["website", "texas_license", "search", "pdl"],
    "employees": ["website", "pdl", "apollo", "search"],
}

SOURCE_LABELS = {
    "website": "the agency's own site (about, team, contact, mailto, tel, JSON-LD)",
    "texas_license": "Texas Department of Insurance open data (licensee name, issue date, status)",
    "opencorporates": "OpenCorporates officer search",
    "search": "a web search for the missing fact (DuckDuckGo, or Serper/Brave/SerpAPI/Google CSE if keyed)",
    "pdl": "People Data Labs",
    "apollo": "Apollo",
    "hunter": "Hunter.io email finder",
    "enrichso": "Enrich.so",
    "fullenrich": "FullEnrich",
    "email_patterns": "name plus domain patterns, checked for MX, verified only if you add a verifier key",
    "google_places": "Google Places business phone",
}

KEY_FOR = {
    "opencorporates": "OPENCORPORATES_API_TOKEN",
    "pdl": "PDL_API_KEY",
    "apollo": "APOLLO_API_KEY",
    "hunter": "HUNTER_API_KEY",
    "enrichso": "ENRICHSO_API_KEY",
    "fullenrich": "FULLENRICH_API_KEY",
    "google_places": "GOOGLE_PLACES_API_KEY",
}

# These run with no key. `search` is always available because DuckDuckGo is the fallback.
ALWAYS_ON = {"website", "texas_license", "email_patterns", "search"}


def plan(missing: set[str], unlocked: set[str]) -> tuple[list[str], list[tuple[str, str]]]:
    """Return (sources to run, locked suggestions as (source, env var)).

    Order follows the most important hole. Age-only does not start with Hunter.
    """
    ranked: list[tuple[int, int, str]] = []
    for field_index, field in enumerate(FIELD_ORDER):
        if field not in missing:
            continue
        for source_index, source in enumerate(SOURCE_CHAIN[field]):
            ranked.append((field_index, source_index, source))
    ranked.sort()
    ordered: list[str] = []
    locked: list[tuple[str, str]] = []
    seen: set[str] = set()
    locked_seen: set[str] = set()
    for _field_index, _source_index, source in ranked:
        if source in seen:
            continue
        seen.add(source)
        if source in unlocked or source in ALWAYS_ON:
            ordered.append(source)
        elif source in KEY_FOR and source not in locked_seen:
            locked.append((source, KEY_FOR[source]))
            locked_seen.add(source)
    return ordered, locked


def describe_gap(missing: set[str], locked: list[tuple[str, str]]) -> list[str]:
    lines: list[str] = []
    if not missing:
        lines.append("Nothing obvious is missing.")
        return lines
    pretty = {
        "owner_name": "the owner, founder, or CEO name",
        "email": "their email",
        "phone": "their phone",
        "age": "an age estimate (this is never a confirmed age)",
        "employees": "a headcount",
    }
    holes = ", ".join(pretty[name] for name in FIELD_ORDER if name in missing)
    lines.append(f"Still missing: {holes}.")
    if "age" in missing and "email" not in missing:
        lines.append("The hole is age, so the next look is a license issue date or a graduation mention, not another email vendor.")
    if "email" in missing and "owner_name" not in missing:
        lines.append("The name is in hand and the email is not. Next is a finder or a pattern on their domain, not a fresh people search.")
    if "phone" in missing and "email" not in missing and "owner_name" not in missing:
        lines.append("Email is in hand. Phone is a different lookup: the site, the license record, or Google Places.")
    for source, env_name in locked:
        lines.append(f"Locked: {SOURCE_LABELS[source]}. Add {env_name} to .env to turn it on.")
    return lines
