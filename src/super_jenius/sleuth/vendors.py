"""Optional paid sources. No key, no call. Parsers are defensive on purpose.

These were checked against the public docs, not against a live account.
A bad response becomes a scoreboard error, not a made-up contact.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from super_jenius.settings import Settings
from super_jenius.sleuth.models import SourceEvent


@dataclass
class VendorHit:
    source: str
    field: str
    value: str
    confidence: float
    url: str
    note: str


async def run_vendor(
    settings: Settings,
    source: str,
    *,
    first: str,
    last: str,
    company: str,
    domain: str,
) -> tuple[list[VendorHit], SourceEvent]:
    event = SourceEvent(source=source, calls=1)
    try:
        if source == "hunter":
            hits, error = await _hunter(settings.hunter_api_key or "", first, last, domain)
        elif source == "enrichso":
            hits, error = await _enrichso(settings.enrichso_api_key or "", first, last, domain)
        elif source == "fullenrich":
            hits, error = await _fullenrich(settings.fullenrich_api_key or "", first, last, company, domain)
        elif source == "apollo":
            hits, error = await _apollo(settings.apollo_api_key or "", first, last, company, domain)
        elif source == "pdl":
            hits, error = await _pdl(settings.pdl_api_key or "", first, last, company, domain)
        elif source == "google_places":
            hits, error = await _places(settings.google_places_api_key or "", company, domain)
        elif source == "opencorporates":
            hits, error = await _opencorporates(settings.opencorporates_api_token or "", company)
        else:
            hits, error = [], f"No adapter for {source}"
    except httpx.HTTPError as exc:
        event.error = f"{type(exc).__name__}: {exc}"
        return [], event
    if error:
        event.error = error
        return [], event
    if hits:
        event.hits = 1
        event.fields = len({hit.field for hit in hits})
    return hits, event


def parse_hunter(payload: dict) -> list[VendorHit]:
    data = payload.get("data") or {}
    email = data.get("email")
    if not email or "not_unlocked" in str(email):
        return []
    score = data.get("score")
    confidence = 0.6
    if isinstance(score, (int, float)):
        confidence = max(0.4, min(0.95, float(score) / 100))
    return [
        VendorHit(
            "hunter",
            "email",
            str(email),
            confidence,
            "https://hunter.io",
            f"Hunter score {score}." if score is not None else "Hunter email finder.",
        )
    ]


def parse_apollo(payload: dict) -> list[VendorHit]:
    person = payload.get("person") or {}
    hits: list[VendorHit] = []
    email = person.get("email")
    if email and "not_unlocked" not in str(email):
        hits.append(VendorHit("apollo", "email", str(email), 0.7, "https://apollo.io", "Apollo people match."))
    org = person.get("organization") or payload.get("organization") or {}
    employees = org.get("estimated_num_employees")
    if isinstance(employees, int) and employees > 0:
        hits.append(
            VendorHit(
                "apollo",
                "employees",
                str(employees),
                0.6,
                "https://apollo.io",
                "Apollo estimated headcount. Treat it as a vendor estimate.",
            )
        )
    return hits


def parse_pdl(payload: dict) -> list[VendorHit]:
    data = payload.get("data") or payload
    hits: list[VendorHit] = []
    email = data.get("work_email") or data.get("recommended_personal_email")
    if email:
        hits.append(VendorHit("pdl", "email", str(email), 0.7, "https://www.peopledatalabs.com", "People Data Labs."))
    phone = data.get("mobile_phone")
    if phone:
        hits.append(VendorHit("pdl", "phone", str(phone), 0.55, "https://www.peopledatalabs.com", "PDL mobile phone. Confirm it before you call."))
    birth = data.get("birth_year")
    if isinstance(birth, int) and 1920 < birth < 2015:
        from datetime import date

        age = date.today().year - birth
        hits.append(
            VendorHit(
                "pdl",
                "age",
                f"about {age}",
                0.55,
                "https://www.peopledatalabs.com",
                f"PDL birth year {birth}, which is about {age} this year. Still an estimate, not a document you saw.",
            )
        )
    return hits


def parse_pdl_company(payload: dict) -> list[VendorHit]:
    data = payload.get("data") or payload
    count = data.get("employee_count")
    if isinstance(count, int) and count > 0:
        return [
            VendorHit(
                "pdl",
                "employees",
                str(count),
                0.6,
                "https://www.peopledatalabs.com",
                "PDL company employee_count. Vendor estimate.",
            )
        ]
    return []


def parse_enrichso(payload: dict) -> list[VendorHit]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    if not isinstance(data, dict):
        return []
    if data.get("found") is False:
        return []
    email = data.get("email")
    if not email:
        return []
    confidence = 0.7 if str(data.get("confidence", "")).lower() == "high" else 0.55
    return [VendorHit("enrichso", "email", str(email), confidence, "https://enrich.so", "Enrich.so email finder.")]


def parse_fullenrich(payload: dict) -> list[VendorHit]:
    rows = payload.get("data") or payload.get("datas") or payload.get("contacts") or []
    if isinstance(rows, dict):
        rows = [rows]
    hits: list[VendorHit] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        contact = row.get("contact") if isinstance(row.get("contact"), dict) else row
        emails = contact.get("work_emails") or contact.get("emails") or []
        if isinstance(emails, dict):
            emails = [emails]
        for item in emails:
            address = item.get("email") if isinstance(item, dict) else item
            if address:
                hits.append(VendorHit("fullenrich", "email", str(address), 0.65, "https://fullenrich.com", "FullEnrich work email."))
                break
        phones = contact.get("phones") or contact.get("phone_numbers") or []
        if isinstance(phones, dict):
            phones = [phones]
        for item in phones:
            number = item.get("number") or item.get("phone") if isinstance(item, dict) else item
            if number:
                hits.append(VendorHit("fullenrich", "phone", str(number), 0.55, "https://fullenrich.com", "FullEnrich phone. Confirm before calling."))
                break
    return hits


def parse_places(payload: dict, domain: str) -> list[VendorHit]:
    places = payload.get("places") or []
    domain = domain.lower().removeprefix("www.")
    for place in places:
        website = str(place.get("websiteUri") or "")
        host = ""
        if website:
            from urllib.parse import urlparse

            host = urlparse(website).netloc.lower().removeprefix("www.")
        phone = place.get("nationalPhoneNumber") or place.get("internationalPhoneNumber")
        if not phone:
            continue
        if domain and host and (host == domain or host.endswith("." + domain) or domain.endswith("." + host)):
            return [
                VendorHit(
                    "google_places",
                    "phone",
                    str(phone),
                    0.75,
                    website or "https://developers.google.com/maps/documentation/places/web-service",
                    "Google Places phone on a listing whose website matches this domain.",
                )
            ]
    return []


def parse_opencorporates_officers(payload: dict, company: str) -> list[VendorHit]:
    results = (payload.get("results") or {}).get("officers") or []
    company_tokens = {token.lower() for token in company.split() if len(token) > 3}
    for item in results:
        officer = item.get("officer") or item
        name = officer.get("name")
        company_name = ((officer.get("company") or {}).get("name") or "")
        overlap = company_tokens & {token.lower() for token in company_name.split() if len(token) > 3}
        position = str(officer.get("position") or "")
        if name and overlap and re_title(position):
            url = officer.get("opencorporates_url") or "https://opencorporates.com"
            return [
                VendorHit(
                    "opencorporates",
                    "owner_name",
                    str(name),
                    0.45,
                    url,
                    f"OpenCorporates lists {name} as {position or 'an officer'} of {company_name}. Confirm it. Filings lag.",
                )
            ]
    return []


def re_title(position: str) -> bool:
    return bool(__import__("re").search(r"director|ceo|president|owner|member|manager|officer", position, __import__("re").I)) or not position


async def _hunter(key: str, first: str, last: str, domain: str) -> tuple[list[VendorHit], str | None]:
    if not (first and last and domain):
        return [], None
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(
            "https://api.hunter.io/v2/email-finder",
            params={"domain": domain, "first_name": first, "last_name": last, "api_key": key},
        )
    if response.status_code >= 400:
        return [], f"Hunter HTTP {response.status_code}"
    return parse_hunter(response.json()), None


async def _enrichso(key: str, first: str, last: str, domain: str) -> tuple[list[VendorHit], str | None]:
    if not (first and last and domain):
        return [], None
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://api.enrich.so/email-finder",
            headers={"Authorization": f"Bearer {key}"},
            json={"firstName": first, "lastName": last, "domain": domain},
        )
        if response.status_code == 404:
            response = await client.get(
                "https://api.enrich.so/v1/api/find-email",
                headers={"Authorization": f"Bearer {key}"},
                params={"fullName": f"{first} {last}", "companyDomain": domain},
            )
        if response.status_code == 202:
            return [], "Enrich.so queued the lookup and did not finish in this call."
    if response.status_code >= 400:
        return [], f"Enrich.so HTTP {response.status_code}"
    return parse_enrichso(response.json()), None


async def _fullenrich(key: str, first: str, last: str, company: str, domain: str) -> tuple[list[VendorHit], str | None]:
    if not (first and last and (domain or company)):
        return [], None
    import asyncio

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://app.fullenrich.com/api/v2/contact/enrich/bulk",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "name": f"{first} {last}",
                "data": [
                    {
                        "first_name": first,
                        "last_name": last,
                        "domain": domain,
                        "company_name": company,
                        "enrich_fields": ["contact.work_emails", "contact.phones"],
                    }
                ],
            },
        )
        if response.status_code >= 400:
            return [], f"FullEnrich HTTP {response.status_code}"
        started = response.json()
        enrichment_id = started.get("enrichment_id") or started.get("id")
        if not enrichment_id:
            parsed = parse_fullenrich(started)
            return parsed, None if parsed else "FullEnrich did not return an id."
        for _ in range(5):
            await asyncio.sleep(2)
            poll = await client.get(
                f"https://app.fullenrich.com/api/v2/contact/enrich/bulk/{enrichment_id}",
                headers={"Authorization": f"Bearer {key}"},
            )
            if poll.status_code >= 400:
                return [], f"FullEnrich poll HTTP {poll.status_code}"
            body = poll.json()
            status = str(body.get("status") or "").upper()
            parsed = parse_fullenrich(body)
            if parsed or status in {"FINISHED", "COMPLETED", "DONE", "FAILED"}:
                return parsed, None
    return [], "FullEnrich was still running when the poll stopped."


async def _apollo(key: str, first: str, last: str, company: str, domain: str) -> tuple[list[VendorHit], str | None]:
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.post(
            "https://api.apollo.io/api/v1/people/match",
            headers={"X-Api-Key": key, "Content-Type": "application/json"},
            json={
                "first_name": first,
                "last_name": last,
                "organization_name": company,
                "domain": domain,
            },
        )
    if response.status_code >= 400:
        return [], f"Apollo HTTP {response.status_code}"
    return parse_apollo(response.json()), None


async def _pdl(key: str, first: str, last: str, company: str, domain: str) -> tuple[list[VendorHit], str | None]:
    hits: list[VendorHit] = []
    async with httpx.AsyncClient(timeout=25) as client:
        if first and last:
            response = await client.get(
                "https://api.peopledatalabs.com/v5/person/enrich",
                headers={"X-Api-Key": key},
                params={"first_name": first, "last_name": last, "company": company},
            )
            if response.status_code == 200:
                hits.extend(parse_pdl(response.json()))
            elif response.status_code not in {404}:
                return [], f"PDL HTTP {response.status_code}"
        if domain:
            response = await client.get(
                "https://api.peopledatalabs.com/v5/company/enrich",
                headers={"X-Api-Key": key},
                params={"website": domain},
            )
            if response.status_code == 200:
                hits.extend(parse_pdl_company(response.json()))
    return hits, None


async def _places(key: str, company: str, domain: str) -> tuple[list[VendorHit], str | None]:
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.post(
            "https://places.googleapis.com/v1/places:searchText",
            headers={
                "X-Goog-Api-Key": key,
                "X-Goog-FieldMask": "places.displayName,places.nationalPhoneNumber,places.internationalPhoneNumber,places.websiteUri",
                "Content-Type": "application/json",
            },
            json={"textQuery": f"{company} insurance"},
        )
    if response.status_code >= 400:
        return [], f"Google Places HTTP {response.status_code}"
    return parse_places(response.json(), domain), None


async def _opencorporates(token: str, company: str) -> tuple[list[VendorHit], str | None]:
    if not company:
        return [], None
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(
            "https://api.opencorporates.com/v0.4/officers/search",
            params={"q": company, "api_token": token, "per_page": 10},
        )
    if response.status_code >= 400:
        return [], f"OpenCorporates HTTP {response.status_code}"
    return parse_opencorporates_officers(response.json(), company), None


async def verify_email(settings: Settings, email: str) -> tuple[str | None, SourceEvent | None]:
    """Return 'valid', 'invalid', or None, plus the scoreboard event of the verifier used."""
    checks = [
        ("millionverifier", settings.millionverifier_api_key),
        ("zerobounce", settings.zerobounce_api_key),
        ("neverbounce", settings.neverbounce_api_key),
        ("reoon", settings.reoon_api_key),
    ]
    for name, key in checks:
        if not key:
            continue
        event = SourceEvent(source=name, calls=1)
        try:
            status, error = await _verify_one(name, key, email)
        except httpx.HTTPError as exc:
            event.error = str(exc)
            return None, event
        if error:
            event.error = error
            return None, event
        if status == "valid":
            event.hits = 1
            event.fields = 1
        return status, event
    return None, None


async def _verify_one(name: str, key: str, email: str) -> tuple[str | None, str | None]:
    async with httpx.AsyncClient(timeout=25) as client:
        if name == "millionverifier":
            response = await client.get(
                "https://api.millionverifier.com/api/v3/",
                params={"api": key, "email": email},
            )
            if response.status_code >= 400:
                return None, f"MillionVerifier HTTP {response.status_code}"
            data = response.json()
            code = str(data.get("result") or data.get("resultcode") or "").lower()
            if code in {"ok", "valid", "1"}:
                return "valid", None
            if code in {"invalid", "0", "2"}:
                return "invalid", None
            return None, None
        if name == "zerobounce":
            response = await client.get(
                "https://api.zerobounce.net/v2/validate",
                params={"api_key": key, "email": email},
            )
            if response.status_code >= 400:
                return None, f"ZeroBounce HTTP {response.status_code}"
            status = str(response.json().get("status") or "").lower()
            if status == "valid":
                return "valid", None
            if status == "invalid":
                return "invalid", None
            return None, None
        if name == "neverbounce":
            response = await client.post(
                "https://api.neverbounce.com/v4/single/check",
                json={"key": key, "email": email},
            )
            if response.status_code >= 400:
                return None, f"NeverBounce HTTP {response.status_code}"
            result = str((response.json().get("result") or "")).lower()
            if result == "valid":
                return "valid", None
            if result == "invalid":
                return "invalid", None
            return None, None
        response = await client.get(
            "https://emailverifier.reoon.com/api/v1/verify",
            params={"email": email, "key": key, "mode": "quick"},
        )
        if response.status_code >= 400:
            return None, f"Reoon HTTP {response.status_code}"
        status = str(response.json().get("status") or "").lower()
        if status == "valid":
            return "valid", None
        if status in {"invalid", "disposable"}:
            return "invalid", None
        return None, None
