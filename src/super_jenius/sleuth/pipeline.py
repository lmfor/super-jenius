"""Crawl, qualify, then fill only the holes. Unknowns stay in the sheet."""

from __future__ import annotations

import asyncio
from datetime import date
from urllib.parse import urlparse

from super_jenius.llm import LLM, LLMError, parse_json_block
from super_jenius.net import Http
from super_jenius.settings import Settings
from super_jenius.sleuth.age import from_text, merge_estimates
from super_jenius.sleuth.crawl import crawl_site, normalize_website
from super_jenius.sleuth.criteria import Criteria
from super_jenius.sleuth.emailwork import candidate_addresses, mail_status, pattern_event, split_name
from super_jenius.sleuth.evidence import extract_evidence
from super_jenius.sleuth.extract import (
    classify_email,
    email_matches_name,
    employee_estimate,
    names_from_text,
    state_city_hints,
)
from super_jenius.sleuth.licenses import NAIC_LOOKUP, age_from_issue, lookup_texas
from super_jenius.sleuth.models import (
    AgeEstimate,
    CriterionResult,
    FieldStatus,
    FieldValue,
    Lead,
    SourceEvent,
    Tri,
)
from super_jenius.sleuth.planner import SOURCE_CHAIN, describe_gap, plan
from super_jenius.sleuth.qualify import PageText, disposition_for, evaluate, rollup
from super_jenius.sleuth.search import discovery_queries, host_blocked, search
from super_jenius.sleuth.vendors import run_vendor, verify_email

VENDOR_SOURCES = {"hunter", "enrichso", "fullenrich", "apollo", "pdl", "google_places", "opencorporates"}


def unlocked_sources(settings: Settings) -> set[str]:
    found: set[str] = set()
    pairs = [
        ("hunter", settings.hunter_api_key),
        ("enrichso", settings.enrichso_api_key),
        ("fullenrich", settings.fullenrich_api_key),
        ("apollo", settings.apollo_api_key),
        ("pdl", settings.pdl_api_key),
        ("google_places", settings.google_places_api_key),
        ("opencorporates", settings.opencorporates_api_token),
    ]
    for name, key in pairs:
        if key:
            found.add(name)
    if any(
        [
            settings.millionverifier_api_key,
            settings.zerobounce_api_key,
            settings.neverbounce_api_key,
            settings.reoon_api_key,
        ]
    ):
        found.add("verifier")
    return found


def skipped_sources(settings: Settings) -> dict[str, str]:
    """Locked sources, so the scoreboard still shows them."""
    wanted = {
        "hunter": "HUNTER_API_KEY",
        "enrichso": "ENRICHSO_API_KEY",
        "fullenrich": "FULLENRICH_API_KEY",
        "apollo": "APOLLO_API_KEY",
        "pdl": "PDL_API_KEY",
        "google_places": "GOOGLE_PLACES_API_KEY",
        "opencorporates": "OPENCORPORATES_API_TOKEN",
        "millionverifier": "MILLIONVERIFIER_API_KEY",
        "zerobounce": "ZEROBOUNCE_API_KEY",
        "neverbounce": "NEVERBOUNCE_API_KEY",
        "reoon": "REOON_API_KEY",
        "serper": "SERPER_API_KEY",
        "brave": "BRAVE_API_KEY",
        "serpapi": "SERPAPI_API_KEY",
        "google_cse": "GOOGLE_CSE_KEY and GOOGLE_CSE_CX",
    }
    have = unlocked_sources(settings)
    backend = settings.search_backend()
    skipped = {}
    for source, env_name in wanted.items():
        if source in have or source == backend:
            continue
        if source in {"serper", "brave", "serpapi", "google_cse"} and backend != "duckduckgo":
            continue
        skipped[source] = f"no key. Add {env_name} to .env"
    skipped["naic_sbs"] = "manual only. NAIC terms forbid automating the download."
    skipped["nipr"] = "no public API. NIPR sells subscriber access."
    return skipped


def apply_field(lead: Lead, name: str, value: str, confidence: float, source: str, url: str | None, note: str) -> bool:
    current: FieldValue = getattr(lead, name)
    if current.locked and not current.blank():
        return False
    if not current.blank() and current.confidence >= confidence:
        return False
    setattr(
        lead,
        name,
        FieldValue(
            value=value,
            status=FieldStatus.FOUND,
            confidence=confidence,
            source=source,
            source_url=url,
            note=note,
            locked=current.locked,
        ),
    )
    return True


def _domain(website: str) -> str:
    host = urlparse(website).netloc.lower().removeprefix("www.")
    return host.split(":")[0]


async def research_lead(
    lead: Lead,
    criteria: Criteria,
    http: Http,
    settings: Settings,
    *,
    max_pages: int = 5,
    search_gaps: bool = True,
) -> Lead:
    lead.website = normalize_website(lead.website)
    lead.domain = _domain(lead.website)
    pages, error = await crawl_site(http, lead.website, max_pages=max_pages)
    lead.pages_fetched = len(pages)
    texts = [
        PageText(url=page.url, title=page.title, text=page.text, headings=page.headings)
        for page in pages
    ]
    combined = "\n".join(page.text for page in pages)
    age: AgeEstimate | None = None
    filled = 0

    if pages and not lead.company:
        lead.company = pages[0].title.split("|")[0].strip()[:80] or lead.domain

    if pages:
        filled += _from_website(lead, pages, combined)
        text_age = from_text(combined, source_url=pages[0].url, owner_name=lead.owner_name.value)
        if text_age is not None:
            age = text_age
            if apply_field(lead, "age", text_age.display(), text_age.confidence, "website", text_age.source_url, text_age.reason):
                filled += 1
        state, city = state_city_hints(combined)
        lead.state_hint = lead.state_hint or state
        lead.city_hint = lead.city_hint or city
        for page in pages:
            if page.npns and not lead.npn:
                lead.npn = page.npns[0]
        lead.evidence = extract_evidence(texts, criteria.target_phrases)
        lead.events.append(
            SourceEvent(source="website", calls=1, hits=1 if filled else 0, fields=filled)
        )
    else:
        lead.error = error or "No pages fetched"
        lead.events.append(SourceEvent(source="website", calls=1, error=lead.error))

    mx = await mail_status(lead.domain) if lead.domain else None
    if mx is True:
        lead.freshness.mx = "mx ok"
    elif mx is False:
        lead.freshness.mx = "no mx"
    else:
        lead.freshness.mx = "dns failed"

    order, locked = plan(lead.missing(), unlocked_sources(settings))
    for source in order:
        if source == "website":
            continue
        if source == "texas_license":
            found_age = await _texas(lead, http, combined)
            if found_age is not None:
                age = merge_estimates(age, found_age)
        elif source == "search":
            if search_gaps and lead.missing() & {"owner_name", "age", "phone", "email"}:
                snippet_age = await _search_gap(lead, http, settings)
                if snippet_age is not None:
                    age = merge_estimates(age, snippet_age)
                    apply_field(
                        lead,
                        "age",
                        age.display() if age else snippet_age.display(),
                        min((age or snippet_age).confidence, 0.45),
                        settings.search_backend(),
                        snippet_age.source_url,
                        "From a search snippet, not a page we opened. " + snippet_age.reason,
                    )
        elif source == "email_patterns":
            await _patterns(lead, settings, mx)
        elif source in VENDOR_SOURCES:
            await _vendor(lead, settings, source)

    if settings.llm_ready() and pages:
        try:
            age = await _llm_overlay(lead, settings, texts, age) or age
        except LLMError as exc:
            lead.events.append(SourceEvent(source="llm", calls=1, error=str(exc)[:200]))

    if lead.age.locked and not lead.age.blank():
        digits = [int(token) for token in __import__("re").findall(r"\d+", lead.age.value or "")]
        if digits:
            number = digits[0]
            age = AgeEstimate(
                low=number,
                high=number,
                confidence=max(lead.age.confidence, 0.5),
                reason=lead.age.note or "Age was already in the input. Sleuth left it alone.",
                source=lead.age.source or "input",
                source_url=lead.age.source_url,
            )
    elif age is not None:
        lead.age = FieldValue(
            value=age.display(),
            status=FieldStatus.FOUND,
            confidence=age.confidence,
            source=age.source,
            source_url=age.source_url,
            note=age.reason,
        )

    _freshness(lead, pages, combined)
    _judge(lead, criteria, texts, age)
    _actions(lead, locked, age)
    return lead


def _from_website(lead: Lead, pages, combined: str) -> int:
    filled = 0
    best: tuple[str, float, str, str] | None = None
    for page in pages:
        for name, confidence, note in names_from_text(f"{page.title}\n{page.headings}\n{page.text}"):
            if best is None or confidence > best[1]:
                best = (name, confidence, note, page.url)
        for name, note in page.people:
            # JSON-LD people were stored without a separate score. Prefer them slightly.
            if "JSON-LD" in note and (best is None or best[1] <= 0.82):
                best = (name, 0.82, note, page.url)
    if best and apply_field(lead, "owner_name", best[0], best[1], "website", best[3], best[2]):
        filled += 1

    emails: list[tuple[str, str, str]] = []
    for page in pages:
        for email in page.emails:
            kind = classify_email(email)
            if kind:
                emails.append((email, kind, page.url))
    owner = lead.owner_name.value or ""
    person = [(email, url) for email, kind, url in emails if kind == "person"]
    company = [(email, url) for email, kind, url in emails if kind == "company"]
    chosen = None
    for email, url in person:
        if owner and email_matches_name(email, owner):
            chosen = (email, 0.86, url, "Address on the site matches the owner's name.")
            break
    if chosen is None and len(person) == 1:
        chosen = (person[0][0], 0.58, person[0][1], "Only personal-looking address published on the site.")
    if chosen and apply_field(lead, "email", chosen[0], chosen[1], "website", chosen[2], chosen[3]):
        filled += 1
    if company and lead.company_email.blank():
        if apply_field(lead, "company_email", company[0][0], 0.7, "website", company[0][1], "Generic inbox published on the site, not proof of the owner's address."):
            pass
    phones = [(phone, page.url) for page in pages for phone in page.phones]
    if phones and apply_field(lead, "phone", phones[0][0], 0.8, "website", phones[0][1], "Phone published on the site."):
        filled += 1
    estimate = employee_estimate(combined)
    if estimate and estimate.value:
        if apply_field(lead, "employees", estimate.value, estimate.confidence, "website", pages[0].url, estimate.note):
            filled += 1
    return filled


async def _texas(lead: Lead, http: Http, combined: str) -> AgeEstimate | None:
    looked = await lookup_texas(
        http,
        owner_name=lead.owner_name.value,
        company=lead.company,
        npn=lead.npn,
        state_hint=lead.state_hint,
        city_hint=lead.city_hint,
        page_text=combined,
    )
    lead.events.append(looked["event"])
    if looked.get("note"):
        lead.notes.append(looked["note"])
    name = looked.get("name")
    pretty = name.title() if name and str(name).isupper() else (name or "")
    applied = 0
    if pretty and apply_field(
        lead,
        "owner_name",
        pretty,
        0.7,
        "texas_license",
        looked.get("url"),
        f"Texas license {looked.get('license_type', '')} / {looked.get('qualification', '')}. NPN {looked.get('npn', '')}.",
    ):
        applied += 1
    if looked.get("state"):
        lead.license_state = str(looked["state"]).strip().upper()
    if looked.get("npn"):
        lead.npn = looked["npn"]
    carriers = looked.get("carriers") or []
    if carriers:
        lead.notes.append("Texas appointments: " + ", ".join(carriers[:8]))
    expiration = looked.get("expiration")
    if expiration:
        lead.freshness.license = "active" if expiration >= date.today() else "expired"
        lead.notes.append(f"Texas license expiration {expiration.isoformat()} ({lead.freshness.license}).")
    issue = looked.get("issue")
    found_age = None
    if issue:
        lead.license_issue_date = issue.isoformat()
        found_age = age_from_issue(issue, looked.get("url") or "")
        applied += 1
    event = looked["event"]
    if event.calls:
        event.fields = applied
        event.hits = 1 if applied or carriers or expiration else 0
    return found_age


async def _search_gap(lead: Lead, http: Http, settings: Settings) -> AgeEstimate | None:
    missing = lead.missing()
    if "owner_name" in missing:
        query = f'"{lead.company}" (owner OR founder OR CEO) insurance'
    elif "age" in missing and lead.owner_name.value:
        query = f'"{lead.owner_name.value}" "{lead.company}" (graduated OR "years old" OR born OR founded)'
    elif "phone" in missing:
        query = f'"{lead.company}" insurance (phone OR tel)'
    else:
        query = f'"{lead.owner_name.value or lead.company}" @{lead.domain}'
    hits, event = await search(http, settings, query, limit=5)
    lead.events.append(event)
    age: AgeEstimate | None = None
    for hit in hits:
        if host_blocked(hit.url) and "age" not in missing:
            # Still read the snippet. Do not open the page.
            pass
        blob = f"{hit.title}\n{hit.snippet}"
        if lead.owner_name.blank():
            names = names_from_text(blob)
            if names:
                name, _confidence, note = names[0]
                if apply_field(lead, "owner_name", name, 0.42, event.source, hit.url, "Search snippet. " + note):
                    event.hits = 1
                    event.fields += 1
        if age is None:
            found = from_text(blob, source_url=hit.url, owner_name=lead.owner_name.value)
            if found is not None:
                found.source = event.source
                found.confidence = min(found.confidence, 0.4)
                age = found
                event.hits = 1
                event.fields += 1
        if lead.email.blank() and lead.owner_name.value:
            import re

            for email in re.findall(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", blob, re.I):
                if classify_email(email) == "person" and email_matches_name(email, lead.owner_name.value):
                    if apply_field(lead, "email", email.lower(), 0.4, event.source, hit.url, "Email appeared in a search snippet. Confirm it."):
                        event.hits = 1
                        event.fields += 1
                    break
    return age


async def _patterns(lead: Lead, settings: Settings, mx: bool | None) -> None:
    if not lead.email.blank():
        lead.events.append(SourceEvent(source="email_patterns", calls=0, skipped="email already found"))
        return
    if not lead.owner_name.value or not lead.domain:
        lead.events.append(SourceEvent(source="email_patterns", calls=1, partials=0))
        return
    candidates = candidate_addresses(lead.owner_name.value, lead.domain)
    if mx is False:
        lead.notes.append(f"No MX for {lead.domain}. Patterns were not offered.")
        lead.events.append(pattern_event([], False, False))
        return
    promoted = False
    if mx is True and "verifier" in unlocked_sources(settings):
        for email in candidates[:4]:
            status, event = await verify_email(settings, email)
            if event is not None:
                lead.events.append(event)
            if status == "valid":
                apply_field(
                    lead,
                    "email",
                    email,
                    0.8,
                    event.source if event else "verifier",
                    None,
                    "Pattern confirmed by a verifier. Still not something the site printed.",
                )
                promoted = True
                break
            if status == "invalid":
                continue
    lead.email_candidates = [] if promoted else candidates
    lead.events.append(pattern_event(candidates, mx is True, promoted))
    if candidates and not promoted and mx is True:
        shown = ", ".join(candidates[:4])
        lead.notes.append(
            f"MX is ok for {lead.domain}. Unverified patterns, not saved as the email: {shown}."
        )


async def _vendor(lead: Lead, settings: Settings, source: str) -> None:
    parts = split_name(lead.owner_name.value or "")
    first, last = parts if parts else ("", "")
    # Places can run on the company alone. The others need a person for email,
    # but Apollo and PDL can still return a headcount from the domain.
    hits, event = await run_vendor(
        settings,
        source,
        first=first,
        last=last,
        company=lead.company,
        domain=lead.domain,
    )
    lead.events.append(event)
    for hit in hits:
        field_name = hit.field
        if field_name == "age":
            # The value is already "about N". Keep the note, which says estimate.
            apply_field(lead, "age", hit.value, hit.confidence, hit.source, hit.url, hit.note)
        elif field_name in {"owner_name", "email", "phone", "employees"}:
            apply_field(lead, field_name, hit.value, hit.confidence, hit.source, hit.url, hit.note)


async def _llm_overlay(lead: Lead, settings: Settings, texts: list[PageText], age: AgeEstimate | None) -> AgeEstimate | None:
    excerpt = "\n\n".join(f"URL: {page.url}\n{page.text[:2500]}" for page in texts)[:9000]
    system = (
        "You extract facts from insurance agency pages. Reply with JSON only. "
        "If the text does not say it, use null. Never invent an email, phone, or age."
    )
    user = (
        "Return JSON with keys owner_name, owner_quote, employees, employees_quote. "
        "owner_name must appear in the text. employees must be a number that appears in the text, or null.\n\n"
        + excerpt
    )
    client = LLM(settings)
    raw = await client.complete(system, user, max_tokens=500)
    data = parse_json_block(raw)
    event = SourceEvent(source="llm", calls=1)
    combined = "\n".join(page.text for page in texts).lower()
    name = data.get("owner_name")
    if isinstance(name, str) and name.strip() and name.lower() in combined and lead.owner_name.blank():
        quote = str(data.get("owner_quote") or "")
        if apply_field(lead, "owner_name", name.strip(), 0.6, "llm", texts[0].url, "LLM, and the name is in the page text. " + quote[:180]):
            event.hits = 1
            event.fields += 1
    employees = data.get("employees")
    # The same headcount rules as the page reader. "W-2 employees" is not 2 people,
    # and a number the heuristic rejected is not accepted from the model either.
    estimate = employee_estimate(combined) if isinstance(employees, int) else None
    if estimate and estimate.value == str(employees) and lead.employees.blank():
        if apply_field(
            lead,
            "employees",
            str(employees),
            0.6,
            "llm",
            texts[0].url,
            "LLM, and that number is in the page text. " + str(data.get("employees_quote") or "")[:180],
        ):
            event.fields += 1
            event.hits = 1
    lead.events.append(event)
    return age


def _freshness(lead: Lead, pages, combined: str) -> None:
    if pages:
        lead.freshness.site_up = "up"
        lead.freshness.site_status = pages[0].status
    else:
        lead.freshness.site_up = "down"
    if lead.owner_name.value:
        if lead.owner_name.value.lower() in combined.lower():
            lead.freshness.person_on_site = "listed"
        else:
            lead.freshness.person_on_site = "not on the pages we read"
    if lead.license_issue_date:
        # expiration is inside the note when we have it; the lookup stores only the issue on the lead.
        # Active vs expired is set here when the note from Texas includes a future year. Recomputed below
        # only when we stored the date. The lookup puts expiration into the age path's sibling; keep a marker.
        pass
    if "Texas appointments" in " ".join(lead.notes) or lead.license_issue_date:
        if any("expired" in note.lower() for note in lead.notes):
            lead.freshness.license = "expired"
        else:
            lead.freshness.license = "see note"


def _judge(lead: Lead, criteria: Criteria, texts: list[PageText], age: AgeEstimate | None) -> None:
    if not texts:
        reason = lead.error or "The site could not be read."
        specialty = criteria.spec("specializes_mortgage_protection")
        results = [
            CriterionResult(id="independent", label="Independently owned, not captive", status=Tri.UNKNOWN, reason=reason),
            CriterionResult(
                id="specializes_mortgage_protection",
                label=specialty.label if specialty else "Specializes in mortgage protection",
                status=Tri.UNKNOWN,
                reason=reason,
            ),
        ]
        from super_jenius.sleuth.qualify import qualify_age, qualify_employees, qualify_location

        employee_spec = criteria.spec("employees_5_to_100")
        age_spec = criteria.spec("owner_under_50")
        results.append(qualify_employees(lead.employees, employee_spec.min or 5, employee_spec.max or 100))
        results.append(qualify_age(age, age_spec.max_age or 50))
        location = qualify_location(
            [],
            criteria.states,
            state_hint=lead.state_hint,
            license_state=lead.license_state,
        )
        if location is not None:
            results.append(location)
        lead.criteria = results
        lead.overall = rollup(results, criteria.required)
        lead.disposition = disposition_for(lead.overall)
        return
    # Multiple Texas appointments are a real independent signal when the page was silent.
    carrier_note = next((note for note in lead.notes if note.startswith("Texas appointments:")), "")
    results, overall, disposition = evaluate(
        criteria,
        texts,
        lead.domain,
        lead.employees,
        age,
        state_hint=lead.state_hint,
        license_state=lead.license_state,
    )
    if carrier_note:
        carriers = [part.strip() for part in carrier_note.split(":", 1)[1].split(",") if part.strip()]
        for item in results:
            if item.id == "independent" and item.status == Tri.UNKNOWN and len(carriers) >= 3:
                item.status = Tri.PASS
                item.reason = f"Texas appointment file lists {len(carriers)} carriers: {', '.join(carriers[:6])}."
                item.source_url = NAIC_LOOKUP
        overall = rollup(results, criteria.required)
        disposition = disposition_for(overall)
    lead.criteria = results
    lead.overall = overall
    lead.disposition = disposition


def _actions(lead: Lead, locked: list[tuple[str, str]], age: AgeEstimate | None) -> None:
    lead.gaps = [name for name in ("owner_name", "email", "phone", "age", "employees") if lead.field(name).blank()]
    # Age can be "found" as a floor and still be UNKNOWN as a criterion.
    age_result = next((item for item in lead.criteria if item.id == "owner_under_50"), None)
    if age_result and age_result.status == Tri.UNKNOWN and "age" not in lead.gaps:
        lead.gaps.append("age_confirmed")
    lines = describe_gap(set(lead.gaps) - {"age_confirmed"}, locked)
    if lead.email_candidates:
        lines.append(
            "Do not mail the patterns yet. They are guesses. Add a verifier key "
            "(MILLIONVERIFIER_API_KEY, ZEROBOUNCE_API_KEY, NEVERBOUNCE_API_KEY, or REOON_API_KEY)."
        )
    if lead.company_email.value and lead.email.blank():
        lines.append(
            f"The site publishes {lead.company_email.value}, which is a generic inbox. It is not saved as the owner's email."
        )
    if age is not None and age.high is None:
        lines.append("The age figure is a floor from a license or a start year. Do not write it as his age in an email.")
    if lead.freshness.site_up == "down":
        lines.append("The site did not load. Anything you already had on this row may be stale.")
    if lead.freshness.mx == "no mx" and lead.email.value and lead.email.value.endswith("@" + lead.domain):
        lines.append("The email's domain has no MX record. Treat it as stale.")
    if not lead.license_issue_date and lead.owner_name.value:
        lines.append(
            f"No state open-data license hit. Look up {lead.owner_name.value} by hand at {NAIC_LOOKUP}. "
            "Do not script that site. Their terms forbid automated downloads. NIPR is the paid national file, and it has no public API."
        )
    unknown = [item.label for item in lead.criteria if item.status == Tri.UNKNOWN]
    if unknown:
        lines.append("UNKNOWN, kept on purpose: " + "; ".join(unknown) + ".")
    lead.next_actions = lines


async def discover_leads(http: Http, settings: Settings, criteria: Criteria, limit: int) -> tuple[list[Lead], list[SourceEvent]]:
    leads: list[Lead] = []
    seen: set[str] = set()
    events: list[SourceEvent] = []
    for query in discovery_queries(criteria.target_phrases, criteria.states):
        hits, event = await search(http, settings, query, limit=10)
        events.append(event)
        for hit in hits:
            if host_blocked(hit.url):
                continue
            parsed = urlparse(hit.url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                continue
            host = parsed.netloc.lower().removeprefix("www.")
            if host in seen:
                continue
            seen.add(host)
            title = hit.title.split("|")[0].split(" - ")[0].strip()
            website = f"{parsed.scheme}://{parsed.netloc}/"
            leads.append(Lead(company=title[:80] or host, website=website))
            if len(leads) >= limit:
                return leads, events
    return leads, events


async def research_many(
    leads: list[Lead],
    criteria: Criteria,
    http: Http,
    settings: Settings,
    *,
    max_pages: int,
    search_gaps: bool,
    concurrency: int,
    on_done=None,
) -> list[Lead]:
    sem = asyncio.Semaphore(concurrency)

    async def one(lead: Lead) -> Lead:
        async with sem:
            try:
                done = await research_lead(
                    lead,
                    criteria,
                    http,
                    settings,
                    max_pages=max_pages,
                    search_gaps=search_gaps,
                )
            except Exception as exc:
                lead.error = f"{type(exc).__name__}: {exc}"
                lead.notes.append(lead.error)
                done = lead
            if on_done:
                on_done(done)
            return done

    return list(await asyncio.gather(*(one(lead) for lead in leads)))
