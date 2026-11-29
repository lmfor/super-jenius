"""Tri-state qualification that does not need an API key.

PASS, FAIL, and UNKNOWN are different answers. A thin page is UNKNOWN.
It is not a failed lead, and it is not dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from super_jenius.sleuth.criteria import Criteria
from super_jenius.sleuth.models import AgeEstimate, CriterionResult, FieldValue, Tri

# Domains that are the carrier or the captive brand itself, not an independent
# agency that happens to mention the brand as one of the companies it shops.
CAPTIVE_DOMAINS = {
    "statefarm.com",
    "allstate.com",
    "farmers.com",
    "farmersinsurance.com",
    "amfam.com",
    "newyorklife.com",
    "northwesternmutual.com",
    "countryfinancial.com",
    "globelifeinsurance.com",
    "globelife.com",
    "primerica.com",
    "bankerslife.com",
    "combinedinsurance.com",
}

# Identity, not a mention in a carrier list and not a job ad recruiting
# captive agents onto the broker side.
_CAPTIVE_IDENTITY = [
    (re.compile(r"\bstate farm(?: insurance)? agent\b", re.I), "The page presents them as a State Farm agent."),
    (re.compile(r"\byour state farm agent\b", re.I), "The page presents them as a State Farm agent."),
    (re.compile(r"\ballstate(?: exclusive)? agent\b", re.I), "The page presents them as an Allstate agent."),
    (re.compile(r"\bfarmers insurance agent\b", re.I), "The page presents them as a Farmers agent."),
    (re.compile(r"\bamerican family(?: insurance)? agent\b", re.I), "The page presents them as an American Family agent."),
    (re.compile(r"\bnew york life(?: insurance)? (?:agent|advisor)\b", re.I), "The page presents them as a New York Life agent."),
    (re.compile(r"\bnorthwestern mutual(?: financial)? (?:advisor|agent|representative)\b", re.I), "The page presents them as Northwestern Mutual."),
    (re.compile(r"\bwe are (?:an? )?(?:exclusive|captive) agent", re.I), "The page says they are a captive or exclusive agent."),
    (re.compile(r"\bi am (?:an? )?(?:exclusive|captive) agent", re.I), "The page says they are a captive or exclusive agent."),
]

_INDEPENDENT = [
    (re.compile(r"\bindependent(?!\s+of)\b", re.I), "The site calls itself independent."),
    (re.compile(r"\bnot (?:a )?captive\b", re.I), "The site says it is not captive."),
    (re.compile(r"\bmultiple (?:insurance )?(?:carriers|companies)\b", re.I), "The site says it works with multiple carriers."),
    (re.compile(r"\b(?:we |i |they )?shops?\b.{0,60}\bcarriers\b", re.I), "The site says it shops carriers."),
    (re.compile(r"\bcompare (?:plans|carriers|companies|options)\b", re.I), "The site says it compares carriers."),
    (re.compile(r"\bnot tied to one\b", re.I), "The site says it is not tied to one company."),
    (re.compile(r"\b(?:don't|do not|does not|doesn't) work for one\b", re.I), "The site says it does not work for one company."),
    (re.compile(r"\bwe represent\b", re.I), "The site says it represents carriers, which is broker language."),
]

# Carriers an independent life agent actually names. Three or more, and the
# page is shopping a panel rather than wearing one brand.
_CARRIERS = [
    "mutual of omaha",
    "transamerica",
    "banner life",
    "pacific life",
    "lincoln financial",
    "lincoln national",
    "protective life",
    "foresters",
    "american amicable",
    "ethos",
    "national life",
    "north american",
    "john hancock",
    "principal ",
    "securian",
    "americo",
    "lafayette life",
    "assurity",
    "sagicor",
    "royal neighbors",
    "liberty bankers",
    "american home life",
    "fidelity life",
    "sbli",
    "aig",
    "prudential",
    "nationwide",
    "pacific life",
    "cincinnati life",
    "oxford life",
    "prosperity life",
]


@dataclass
class PageText:
    url: str
    title: str
    text: str
    headings: str = ""


def _blob(pages: list[PageText]) -> str:
    return "\n".join(page.text for page in pages)


def _titles(pages: list[PageText]) -> str:
    return "\n".join(f"{page.title}\n{page.headings}" for page in pages)


def registrable_domain(host: str) -> str:
    host = host.lower().split(":")[0].removeprefix("www.")
    parts = host.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def qualify_independent(pages: list[PageText], domain: str) -> CriterionResult:
    label = "Independently owned, not captive"
    root = registrable_domain(domain) if domain else ""
    title = _titles(pages)
    body = _blob(pages)
    if root in CAPTIVE_DOMAINS:
        return CriterionResult(
            id="independent",
            label=label,
            status=Tri.FAIL,
            reason=f"The site is on {root}, which is the carrier or captive brand itself, not an independent agency.",
            source_url=pages[0].url if pages else None,
        )
    for pattern, reason in _CAPTIVE_IDENTITY:
        if pattern.search(title):
            return CriterionResult(
                id="independent",
                label=label,
                status=Tri.FAIL,
                reason=reason + " It is in the title or a heading.",
                source_url=pages[0].url if pages else None,
            )
    signals = [reason for pattern, reason in _INDEPENDENT if pattern.search(body)]
    named = sorted({carrier.strip() for carrier in _CARRIERS if carrier in body.lower()})
    if len(named) >= 3:
        signals.append(
            "Names "
            + str(len(named))
            + " carriers ("
            + ", ".join(named[:6])
            + ")."
        )
    if signals:
        return CriterionResult(
            id="independent",
            label=label,
            status=Tri.PASS,
            reason=" ".join(signals),
            source_url=_first_url_matching(pages, _INDEPENDENT) or (pages[0].url if pages else None),
        )
    for pattern, reason in _CAPTIVE_IDENTITY:
        if pattern.search(body):
            return CriterionResult(
                id="independent",
                label=label,
                status=Tri.FAIL,
                reason=reason + " No independent-agency language alongside it.",
                source_url=pages[0].url if pages else None,
            )
    if not body.strip():
        why = "No page text. Could not tell independent from captive."
    else:
        why = (
            "No captive-brand identity and no 'we shop multiple carriers' language. "
            "Left as UNKNOWN so it is not thrown out."
        )
    return CriterionResult(
        id="independent",
        label=label,
        status=Tri.UNKNOWN,
        reason=why,
        source_url=pages[0].url if pages else None,
    )


def _first_url_matching(pages: list[PageText], patterns: list[tuple[re.Pattern[str], str]]) -> str | None:
    for page in pages:
        for pattern, _reason in patterns:
            if pattern.search(page.text):
                return page.url
    return None


def qualify_specialty(pages: list[PageText], phrases: list[str]) -> CriterionResult:
    if not phrases:
        phrases = ["mortgage protection"]
    label = f"Specializes in {phrases[0]}"
    total = 0
    first_url: str | None = None
    in_title = False
    near_specialty = False
    window = re.compile(
        r"(specializ\w*|our specialty|we focus|our focus|niche).{0,160}("
        + "|".join(re.escape(phrase) for phrase in phrases)
        + r")|("
        + "|".join(re.escape(phrase) for phrase in phrases)
        + r").{0,160}(specializ\w*|our specialty|we focus|our focus|niche)",
        re.I | re.S,
    )
    for page in pages:
        blob = page.text.lower()
        heading = f"{page.title}\n{page.headings}".lower()
        for phrase in phrases:
            count = blob.count(phrase.lower())
            if count and first_url is None:
                first_url = page.url
            total += count
            if phrase.lower() in heading:
                in_title = True
        if window.search(page.text):
            near_specialty = True
    if total == 0:
        return CriterionResult(
            id="specializes_mortgage_protection",
            label=label,
            status=Tri.FAIL,
            reason="None of the target phrases appear on the pages we could read.",
            source_url=pages[0].url if pages else None,
        )
    if in_title or near_specialty or total >= 2:
        bits = [f"The phrase appears {total} time{'s' if total != 1 else ''}."]
        if in_title:
            bits.append("It is in a title or heading.")
        if near_specialty:
            bits.append("Specialty language sits next to it.")
        return CriterionResult(
            id="specializes_mortgage_protection",
            label=label,
            status=Tri.PASS,
            reason=" ".join(bits),
            source_url=first_url,
        )
    return CriterionResult(
        id="specializes_mortgage_protection",
        label=label,
        status=Tri.UNKNOWN,
        reason="Mentioned once, with no specialty language. Not enough to call it their niche, and not enough to throw the lead out.",
        source_url=first_url,
    )


def qualify_employees(field: FieldValue, low: int, high: int) -> CriterionResult:
    label = f"{low} to {high} employees"
    if field.blank():
        return CriterionResult(
            id="employees_5_to_100",
            label=label,
            status=Tri.UNKNOWN,
            reason="No employee count. UNKNOWN, not a fail. " + (field.note or "Nothing on the site or in an unlocked source."),
            source_url=field.source_url,
        )
    numbers = [int(token) for token in re.findall(r"\d+", field.value or "")]
    if not numbers:
        return CriterionResult(
            id="employees_5_to_100",
            label=label,
            status=Tri.UNKNOWN,
            reason=f"Could not read a number from {field.value!r}.",
            source_url=field.source_url,
        )
    if field.confidence < 0.55:
        return CriterionResult(
            id="employees_5_to_100",
            label=label,
            status=Tri.UNKNOWN,
            reason=(
                f"Soft estimate {field.value} (confidence {field.confidence:.2f}). "
                f"Too weak to pass or fail the {low}-{high} test. "
                + field.note
            ),
            source_url=field.source_url,
        )
    if "-" in (field.value or "") and len(numbers) >= 2:
        lo, hi = numbers[0], numbers[1]
    else:
        lo = hi = numbers[0]
    note = field.note or f"From {field.source or 'the site'}."
    if hi < low or lo > high:
        return CriterionResult(
            id="employees_5_to_100",
            label=label,
            status=Tri.FAIL,
            reason=f"Estimate {field.value} is outside {low}-{high}. {note}",
            source_url=field.source_url,
        )
    if lo >= low and hi <= high:
        return CriterionResult(
            id="employees_5_to_100",
            label=label,
            status=Tri.PASS,
            reason=f"Estimate {field.value} is inside {low}-{high}. {note}",
            source_url=field.source_url,
        )
    return CriterionResult(
        id="employees_5_to_100",
        label=label,
        status=Tri.UNKNOWN,
        reason=f"Range {field.value} overlaps {low}-{high} but does not sit inside it. {note}",
        source_url=field.source_url,
    )


def qualify_age(estimate: AgeEstimate | None, max_age: int = 50) -> CriterionResult:
    label = f"Owner, founder, or CEO is under {max_age}"
    if estimate is None or (estimate.low is None and estimate.high is None):
        return CriterionResult(
            id="owner_under_50",
            label=label,
            status=Tri.UNKNOWN,
            reason="No age signal. This is UNKNOWN, not a no. Age is never filled in from a hunch.",
        )
    reason = (
        f"ESTIMATE {estimate.display()} (confidence {estimate.confidence:.2f}). "
        f"{estimate.reason}"
    )
    url = estimate.source_url
    if estimate.high is not None and estimate.high < max_age and estimate.confidence >= 0.45:
        return CriterionResult(
            id="owner_under_50",
            label=label,
            status=Tri.PASS,
            reason=reason + f" High end is under {max_age}.",
            source_url=url,
        )
    if estimate.low is not None and estimate.low >= max_age:
        return CriterionResult(
            id="owner_under_50",
            label=label,
            status=Tri.FAIL,
            reason=reason + f" The floor is already {estimate.low}, which is not under {max_age}.",
            source_url=url,
        )
    return CriterionResult(
        id="owner_under_50",
        label=label,
        status=Tri.UNKNOWN,
        reason=reason + f" Not enough to say under {max_age}, and not enough to rule them out.",
        source_url=url,
    )


def rollup(results: list[CriterionResult], required: list[str]) -> Tri:
    by_id = {item.id: item for item in results}
    saw_unknown = False
    for criterion_id in required:
        item = by_id.get(criterion_id)
        if item is None or item.status == Tri.UNKNOWN:
            saw_unknown = True
            continue
        if item.status == Tri.FAIL:
            return Tri.FAIL
    if saw_unknown:
        return Tri.UNKNOWN
    return Tri.PASS


def disposition_for(overall: Tri) -> str:
    if overall == Tri.PASS:
        return "qualified"
    if overall == Tri.FAIL:
        return "disqualified"
    return "needs_review"


def qualify_location(
    pages: list[PageText],
    states: list[str],
    *,
    state_hint: str | None = None,
    license_state: str | None = None,
) -> CriterionResult | None:
    """PASS on a listed state, FAIL only when the base is clearly somewhere else.

    An empty list skips the check. A license in another state, by itself, is
    not proof they are based there. Non-resident licenses are common.
    """
    from super_jenius.sleuth.extract import _PLACEHOLDER_NEAR, _STATE_CODES

    wanted: list[str] = []
    for item in states or []:
        code = str(item).strip().upper()
        if code and code not in wanted:
            wanted.append(code)
    if not wanted:
        return None
    label = "Based in " + " or ".join(wanted)
    text = _blob(pages)
    pairs: list[str] = []
    for match in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?),\s*([A-Z]{2})\b", text):
        code = match.group(2)
        if code not in _STATE_CODES or code in pairs:
            continue
        window = text[max(0, match.start() - 120) : match.end() + 80]
        if _PLACEHOLDER_NEAR.search(window):
            continue
        pairs.append(code)
    license = (license_state or "").strip().upper()
    hint = (state_hint or "").strip().upper()
    if license and license in wanted:
        return CriterionResult(
            id="in_states",
            label=label,
            status=Tri.PASS,
            reason=f"License state is {license}.",
        )
    if any(code in wanted for code in pairs):
        found = ", ".join(code for code in pairs if code in wanted)
        return CriterionResult(
            id="in_states",
            label=label,
            status=Tri.PASS,
            reason=f"An address on the site is in {found}.",
            source_url=pages[0].url if pages else None,
        )
    if hint and hint in wanted and not pairs:
        return CriterionResult(
            id="in_states",
            label=label,
            status=Tri.PASS,
            reason=f"The site points at {hint}.",
            source_url=pages[0].url if pages else None,
        )
    if pairs and all(code not in wanted for code in pairs):
        return CriterionResult(
            id="in_states",
            label=label,
            status=Tri.FAIL,
            reason=f"Address shows {', '.join(pairs)}, not {' or '.join(wanted)}.",
            source_url=pages[0].url if pages else None,
        )
    if hint and hint not in wanted and not pairs:
        return CriterionResult(
            id="in_states",
            label=label,
            status=Tri.FAIL,
            reason=f"The site points at {hint}, not {' or '.join(wanted)}.",
            source_url=pages[0].url if pages else None,
        )
    return CriterionResult(
        id="in_states",
        label=label,
        status=Tri.UNKNOWN,
        reason=f"No clear home state. Looking for {' or '.join(wanted)}.",
        source_url=pages[0].url if pages else None,
    )


def evaluate(
    criteria: Criteria,
    pages: list[PageText],
    domain: str,
    employees: FieldValue,
    age: AgeEstimate | None,
    *,
    state_hint: str | None = None,
    license_state: str | None = None,
) -> tuple[list[CriterionResult], Tri, str]:
    results = [
        qualify_independent(pages, domain),
        qualify_specialty(pages, criteria.target_phrases),
    ]
    employee_spec = criteria.spec("employees_5_to_100")
    age_spec = criteria.spec("owner_under_50")
    results.append(
        qualify_employees(
            employees,
            employee_spec.min if employee_spec and employee_spec.min is not None else 5,
            employee_spec.max if employee_spec and employee_spec.max is not None else 100,
        )
    )
    results.append(qualify_age(age, age_spec.max_age if age_spec and age_spec.max_age else 50))
    location = qualify_location(pages, criteria.states, state_hint=state_hint, license_state=license_state)
    if location is not None:
        results.append(location)
    # Keep any extra required ids the file names but we don't have a checker for.
    known = {item.id for item in results}
    for criterion_id in criteria.required:
        if criterion_id not in known:
            spec = criteria.spec(criterion_id)
            results.append(
                CriterionResult(
                    id=criterion_id,
                    label=spec.label if spec else criterion_id,
                    status=Tri.UNKNOWN,
                    reason="No checker for this criterion id yet.",
                )
            )
    overall = rollup(results, criteria.required)
    return results, overall, disposition_for(overall)
