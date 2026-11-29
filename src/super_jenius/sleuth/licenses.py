"""Texas open-data license lookup.

NAIC's State Based Systems terms forbid automating their download, so this
does not call sbs.naic.org. NIPR's producer database has no public API.
Texas publishes the licensee file for this exact use, with no key.

A hit has to earn it: same NPN, or the same city, or the site says Texas.
A Texan who shares a name with a Californian is not a match.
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
        rows, error, source_url = await _soda(
            http,
            AGENTS,
            {"$where": where, "$limit": "15"},
        )
    elif company:
        where = _where_name("org_name", company)
        if where:
            rows, error, source_url = await _soda(http, AGENCIES, {"$where": where, "$limit": "10"})
    if error:
        event.error = error
        return result

    matched = []
    for row in rows:
        record_name = str(row.get("name") or row.get("org_name") or "")
        if owner_name and not token_match(record_name, owner_name):
            continue
        if npn and str(row.get("npn")) != str(int(npn)):
            continue
        if not _acceptable(row, npn=npn, state_hint=state_hint, city_hint=city_hint, page_text=page_text):
            continue
        matched.append(row)
    if not matched:
        event.calls = 1
        result["note"] = (
            "No Texas license row matched this agency tightly enough to trust. "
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


def _acceptable(row: dict, *, npn: str | None, state_hint: str | None, city_hint: str | None, page_text: str) -> bool:
    if npn and str(row.get("npn")) == str(int(npn)):
        return True
    city = str(row.get("city") or "").strip()
    state = str(row.get("state") or "").strip().upper()
    text = page_text.lower()
    if city_hint and city and city_hint.lower() == city.lower():
        return True
    if state_hint == "TX" and state == "TX":
        return True
    if city and len(city) >= 4 and city.lower() in text:
        return True
    return False


def age_from_issue(issued: date, url: str) -> AgeEstimate:
    from super_jenius.sleuth.age import from_license_issue

    estimate = from_license_issue(issued, source_url=url)
    return estimate
