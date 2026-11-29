"""Age is a range with a reason. A license date is a floor. It is not a birthday."""

from __future__ import annotations

import re
from datetime import date

from super_jenius.sleuth.models import AgeEstimate


def years_between(start: date, today: date) -> int:
    return today.year - start.year - ((today.month, today.day) < (start.month, start.day))


def from_license_issue(issued: date, today: date | None = None, source_url: str | None = None) -> AgeEstimate:
    today = today or date.today()
    elapsed = years_between(issued, today)
    low = 18 + max(elapsed, 0)
    return AgeEstimate(
        low=low,
        high=None,
        confidence=0.35,
        reason=(
            f"License issued {issued.isoformat()}. A new licensee is at least 18, "
            f"so this person is about {low} or older. That is a floor, not an age."
        ),
        source="texas_license",
        source_url=source_url,
    )


_YEARS_OLD = re.compile(r"\b(?:i am|i'm|he is|he's|she is|she's|age)\s+(\d{2})\b|\b(\d{2})\s+years old\b", re.I)
_BORN = re.compile(r"\bborn (?:in |on )?(?:[A-Za-z]+ )?(19\d{2}|20\d{2})\b", re.I)
_GRAD = re.compile(
    r"\b(?:class of|graduated(?: from [^.]{0,40})? in|graduation(?: year)?[: ]+)\s*((?:19|20)\d{2})\b",
    re.I,
)
_STARTED = re.compile(
    r"\b(?:in the business since|started in (?:the )?(?:insurance|business)(?: industry)? in|licensed since|selling insurance since)\s+((?:19|20)\d{2})\b",
    re.I,
)


def _near_owner(text: str, start: int, end: int, owner_name: str | None) -> bool:
    """An age on an insurance page is usually a product rule, not the owner's age.

    Keep it only when the owner's last name sits in the same breath.
    """
    if not owner_name:
        return False
    last = owner_name.split()[-1].lower()
    if len(last) < 3:
        return False
    window = text[max(0, start - 160) : end + 80].lower()
    return last in window


def from_text(
    text: str,
    today: date | None = None,
    source_url: str | None = None,
    owner_name: str | None = None,
) -> AgeEstimate | None:
    today = today or date.today()
    for match in _YEARS_OLD.finditer(text):
        if not _near_owner(text, match.start(), match.end(), owner_name):
            continue
        age = int(match.group(1) or match.group(2))
        if 18 <= age <= 90:
            return AgeEstimate(
                low=age,
                high=age,
                confidence=0.7,
                reason=(
                    f"The page says {age} years old next to the name {owner_name}. "
                    "Still treat it as what the page claims, not as an ID."
                ),
                source="website",
                source_url=source_url,
            )
    for match in _BORN.finditer(text):
        if not _near_owner(text, match.start(), match.end(), owner_name):
            continue
        year = int(match.group(1))
        age = today.year - year
        if 18 <= age <= 95:
            return AgeEstimate(
                low=age,
                high=age,
                confidence=0.65,
                reason=f"Near {owner_name}, the page says born in {year}, which is about {age} in {today.year}.",
                source="website",
                source_url=source_url,
            )
    for match in _GRAD.finditer(text):
        if not _near_owner(text, match.start(), match.end(), owner_name):
            continue
        year = int(match.group(1))
        # 22 is a common age at a bachelor's graduation. The band is wide on purpose.
        center = 22 + (today.year - year)
        low, high = center - 4, center + 5
        if 18 <= low <= 90:
            return AgeEstimate(
                low=low,
                high=high,
                confidence=0.4,
                reason=(
                    f"Near {owner_name}, graduation year {year}. Assuming about age 22 at graduation "
                    f"gives roughly {low}-{high} in {today.year}. A later degree would move this."
                ),
                source="website",
                source_url=source_url,
            )
    for match in _STARTED.finditer(text):
        if not _near_owner(text, match.start(), match.end(), owner_name):
            continue
        year = int(match.group(1))
        elapsed = today.year - year
        if 0 <= elapsed <= 70:
            low = 22 + elapsed
            high = 40 + elapsed
            return AgeEstimate(
                low=low,
                high=high,
                confidence=0.35,
                reason=(
                    f"Near {owner_name}, in the business since {year} ({elapsed} years). "
                    f"If they started between 22 and 40, they are about {low}-{high} now. Wide on purpose."
                ),
                source="website",
                source_url=source_url,
            )
    return None


def merge_estimates(*parts: AgeEstimate | None) -> AgeEstimate | None:
    items = [part for part in parts if part is not None]
    if not items:
        return None
    best = max(items, key=lambda item: item.confidence)
    lows = [item.low for item in items if item.low is not None]
    highs = [item.high for item in items if item.high is not None]
    low = max(lows) if lows else None
    high = min(highs) if highs else None
    if low is not None and high is not None and low > high:
        return AgeEstimate(
            low=low,
            high=None,
            confidence=min(best.confidence, 0.3),
            reason=(
                "The signals disagree, so only the floor is kept. "
                + " ".join(item.reason for item in items)
            ),
            source=best.source,
            source_url=best.source_url,
        )
    reasons = []
    seen = set()
    for item in items:
        if item.reason and item.reason not in seen:
            seen.add(item.reason)
            reasons.append(item.reason)
    return AgeEstimate(
        low=low,
        high=high,
        confidence=best.confidence,
        reason=" ".join(reasons),
        source=best.source,
        source_url=best.source_url,
    )
