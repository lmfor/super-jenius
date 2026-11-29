"""Texas open-data license lookup.

NAIC's State Based Systems terms forbid automating their download, so this
does not call sbs.naic.org. NIPR's producer database has no public API.
Texas publishes the licensee file for this exact use, with no key.

A hit has to earn it. Same NPN, the same city, or the agency name. A shared
name is not enough, and "the site mentions Texas" is not enough when more
than one licensee has that name. A city on the site that is a different city
from the license row is a conflict, not a match. Ambiguous rows are not bound.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import urlencode

from super_jenius.net import Http
from super_jenius.sleuth.models import AgeEstimate, SourceEvent

AGENTS = "https://data.texas.gov/resource/kxv3-diwf.json"
AGENCIES = "https://data.texas.gov/resource/3yqc-fcdt.json"
APPOINTMENTS = "https://data.texas.gov/resource/avjc-7u2m.json"
DATASET = "https://data.texas.gov/dataset/Insurance-agents-adjusters-and-people-approved-to-/kxv3-diwf"
NAIC_LOOKUP = "https://sbs.naic.org/solar-external-lookup/"


def token_match(record_name: str, query: str) -> bool:
    """Whole tokens only. MIRES matches ALEK MIRES. It does not match RAMIRES."""
    record_tokens = re.findall(r"[A-Z0-9]+", record_name.upper())
    query_tokens = re.findall(r"[A-Z0-9]+", query.upper())
    if not query_tokens:
        return False
    if len(query_tokens) >= 2:
        return record_tokens == query_tokens
    return query_tokens[0] in record_tokens


def _safe(value: str) -> str | None:
    value = " ".join(value.split())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .'\-]{0,80}", value):
        return None
    return value.replace("'", "''")


def _where_name(column: str, name: str) -> str | None:
    safe = _safe(name)
    if safe is None:
        return None
    upper = safe.upper()
    return f"upper({column}) = '{upper}'"


async def _soda(http: Http, base: str, params: dict[str, str]) -> tuple[list[dict], str | None, str]:
    url = base + "?" + urlencode(params)
    fetched = await http.get(url, respect_robots=True, ttl=60 * 60 * 24 * 7, accept="application/json")
    if fetched.error and not fetched.body:
        return [], fetched.error, url
    if fetched.status >= 400:
        return [], fetched.error or f"HTTP {fetched.status}", url
    import json

    try:
        data = json.loads(fetched.body)
    except json.JSONDecodeError:
        return [], "Texas open data did not return JSON", url
    if not isinstance(data, list):
        return [], "Unexpected Texas open data shape", url
    return data, None, url


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _lifeish(row: dict) -> bool:
    blob = f"{row.get('license_type', '')} {row.get('qualification', '')}".lower()
    return "life" in blob


async def lookup_texas(
    http: Http,
    *,
    owner_name: str | None,
    company: str,
    npn: str | None,
    state_hint: str | None,
    city_hint: str | None,
    page_text: str,
) -> dict:
    """Return a dict of what the license file actually supported.

    Keys: event, name, npn, issue, expiration, url, carriers, note.
    """
    event = SourceEvent(source="texas_license", calls=1)
    result: dict = {"event": event, "carriers": []}
    if npn and not re.fullmatch(r"\d{5,12}", npn):
        npn = None
    # A named state that is not Texas, and no NPN, means a Texas name search
    # would attach the wrong human. Skip it.
    if state_hint and state_hint != "TX" and not npn:
        event.calls = 0
        event.skipped = f"site looks like {state_hint}, not Texas"
        result["note"] = (
            f"Site looks like {state_hint}, not Texas, and no NPN was printed. "
            "Texas open data was not used. "
            f"Look the name up by hand at {NAIC_LOOKUP} (NAIC forbids automating that site)."
        )
        return result

    rows: list[dict] = []
    source_url = DATASET
    error = None
    if npn:
        rows, error, source_url = await _soda(http, AGENTS, {"$where": f"npn={int(npn)}", "$limit": "20"})
    elif owner_name:
        where = _where_name("name", owner_name)
        if where is None:
            event.error = "Owner name had characters the license query will not send."
            return result
        # A common name fills a short page. Ask for enough rows to see the collision.
        rows, error, source_url = await _soda(
            http,
            AGENTS,
            {"$where": where, "$limit": "50"},
        )
    elif company:
        where = _where_name("org_name", company)
        if where:
            rows, error, source_url = await _soda(http, AGENCIES, {"$where": where, "$limit": "10"})
    if error:
        event.error = error
        return result

    matched, why = select_license_rows(
        rows,
        owner_name=owner_name,
        company=company,
        npn=npn,
        state_hint=state_hint,
        city_hint=city_hint,
        page_text=page_text,
        truncated=len(rows) >= 50 and not npn,
    )
    if not matched:
        event.calls = 1
        if why == "ambiguous":
            result["note"] = (
                "Texas open data has more than one licensee with this name, and nothing "
                "on the site (NPN, city, or agency) picks one of them. Age stays unknown. "
                f"Manual lookup: {NAIC_LOOKUP}"
            )
        else:
            result["note"] = (
                "No Texas license row matched this agency tightly enough to trust. "
                "A shared name, or a different city, is not a match. "
                f"Manual lookup: {NAIC_LOOKUP}"
            )
        return result

    life = [row for row in matched if _lifeish(row)] or matched
    life.sort(key=lambda row: row.get("license_issue_date") or "9999")
    best = life[0]
    issue = _parse_date(best.get("license_issue_date"))
    expiration = _parse_date(best.get("expiration_date"))
    event.hits = 1
    event.fields = 1
    result.update(
        {
            "name": str(best.get("name") or best.get("org_name") or ""),
            "npn": str(best.get("npn") or ""),
            "issue": issue,
            "expiration": expiration,
            "url": source_url,
            "license_type": str(best.get("license_type") or ""),
            "qualification": str(best.get("qualification") or ""),
            "city": str(best.get("city") or ""),
            "state": str(best.get("state") or ""),
        }
    )
    if result["npn"]:
        appointments, appt_error, _appt_url = await _soda(
            http,
            APPOINTMENTS,
            {
                "$select": "company,appointment_type,agency_name,active_date",
                "$where": f"npn='{int(result['npn'])}'",
                "$limit": "40",
            },
        )
        if appt_error:
            result["appt_error"] = appt_error
        else:
            carriers = sorted({str(row.get("company")) for row in appointments if row.get("company")})
            result["carriers"] = carriers
            if carriers:
                event.partials += 1
    return result


_AGENCY_SKIP = {
    "the",
    "and",
    "insurance",
    "agency",
    "group",
    "financial",
    "services",
    "llc",
    "inc",
    "company",
    "mortgage",
    "protection",
    "life",
}


def _npn_key(row: dict) -> str:
    return str(row.get("npn") or "")


def _row_city(row: dict) -> str:
    return str(row.get("city") or "").strip()


def _row_state(row: dict) -> str:
    return str(row.get("state") or "").strip().upper()


def _agency_corroborates(row: dict, company: str) -> bool:
    """The license row names this agency. The person's own name does not count."""
    blob = " ".join(str(row.get(key) or "") for key in ("org_name", "agency_name", "company")).lower()
    if not blob.strip() or not company:
        return False
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", company.lower())
        if len(token) > 3 and token not in _AGENCY_SKIP
    ]
    return any(token in blob for token in tokens)


def _signal(
    row: dict,
    *,
    npn: str | None,
    state_hint: str | None,
    city_hint: str | None,
    page_text: str,
    company: str,
) -> str:
    """How this row is tied to the site. 'conflict' and 'none' are not bindings."""
    if npn and _npn_key(row) == str(int(npn)):
        return "npn"
    city = _row_city(row)
    state = _row_state(row)
    if city_hint and city:
        if city_hint.lower() == city.lower():
            return "city"
        # Dallas on the page and Horseshoe Bay on the license are different people.
        return "conflict"
    if _agency_corroborates(row, company):
        return "agency"
    if city and len(city) >= 4 and re.search(rf"\b{re.escape(city)}\b", page_text, re.I):
        return "city"
    if state_hint and state == state_hint:
        return "state"
    return "none"


def select_license_rows(
    rows: list[dict],
    *,
    owner_name: str | None,
    company: str = "",
    npn: str | None,
    state_hint: str | None,
    city_hint: str | None,
    page_text: str,
    truncated: bool = False,
) -> tuple[list[dict], str]:
    """Rows for one corroborated person, plus why. Empty when nobody should be bound.

    NPN, city, or agency can bind one person. The state alone can bind only when
    exactly one licensee in that state has the name, and the result page was not
    cut off. Several corroborated people is ambiguous: bind none.
    """
    if npn and not re.fullmatch(r"\d{5,12}", npn):
        npn = None
    considered: list[dict] = []
    for row in rows:
        record_name = str(row.get("name") or row.get("org_name") or "")
        same_npn = bool(npn and _npn_key(row) == str(int(npn)))
        if owner_name and not same_npn and not token_match(record_name, owner_name):
            continue
        if npn and not same_npn:
            continue
        considered.append(row)
    if not considered:
        return [], "none"

    ranked: list[tuple[str, dict]] = []
    for row in considered:
        kind = _signal(
            row,
            npn=npn,
            state_hint=state_hint,
            city_hint=city_hint,
            page_text=page_text,
            company=company,
        )
        if kind in {"npn", "city", "agency", "state"}:
            ranked.append((kind, row))
    if not ranked:
        return [], "none"

    def people(kinds: set[str]) -> dict[str, list[dict]]:
        grouped: dict[str, list[dict]] = {}
        for kind, row in ranked:
            if kind not in kinds:
                continue
            grouped.setdefault(_npn_key(row), []).append(row)
        return grouped

    # A printed NPN wins, even when the license city is not the site's city.
    if npn:
        chosen = people({"npn"})
        if len(chosen) == 1:
            return next(iter(chosen.values())), "npn"
        if len(chosen) > 1:
            return [], "ambiguous"

    for kinds, label in (({"city", "agency"}, "city"), ({"state"}, "state")):
        chosen = people(kinds)
        if not chosen:
            continue
        if len(chosen) > 1:
            return [], "ambiguous"
        if label == "state" and (truncated or len(chosen) != 1):
            return [], "ambiguous"
        # State-only is the weakest signal. Use it only for a single person.
        if label == "state" and len({_npn_key(row) for row in considered if _row_state(row) == (state_hint or "")}) != 1:
            return [], "ambiguous"
        return next(iter(chosen.values())), label
    return [], "none"


def age_from_issue(issued: date, url: str) -> AgeEstimate:
    from super_jenius.sleuth.age import from_license_issue

    estimate = from_license_issue(issued, source_url=url)
    return estimate
