"""Shared shapes for a lead, a field, and a criterion result.

Every value that came from somewhere carries a status, a confidence, a source
name, and a URL when one exists. Age is an estimate. UNKNOWN is a real answer,
not a polite way of saying no.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Tri(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


class FieldStatus(str, Enum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"


class FieldValue(BaseModel):
    value: str | None = None
    status: FieldStatus = FieldStatus.UNKNOWN
    confidence: float = 0.0
    source: str = ""
    source_url: str | None = None
    note: str = ""
    locked: bool = False

    def blank(self) -> bool:
        return self.status != FieldStatus.FOUND or not (self.value or "").strip()


class Evidence(BaseModel):
    phrase: str
    quote: str
    url: str


class CriterionResult(BaseModel):
    id: str
    label: str
    status: Tri
    reason: str
    source_url: str | None = None


class SourceEvent(BaseModel):
    source: str
    calls: int = 0
    hits: int = 0
    fields: int = 0
    partials: int = 0
    error: str | None = None
    skipped: str | None = None


class Freshness(BaseModel):
    site_up: str = "unknown"
    site_status: int | None = None
    mx: str = "unknown"
    person_on_site: str = "unknown"
    license: str = "unknown"
    note: str = ""


class AgeEstimate(BaseModel):
    """A range, never a birthday we didn't see.

    `low` is the youngest this person could reasonably be given the evidence.
    `high` is the oldest. Either side may be missing. A license issue date
    sets `low` and leaves `high` empty on purpose.
    """

    low: int | None = None
    high: int | None = None
    confidence: float = 0.0
    reason: str = ""
    source: str = ""
    source_url: str | None = None

    def display(self) -> str:
        if self.low is not None and self.high is not None:
            if self.low == self.high:
                return f"about {self.low}"
            return f"{self.low}-{self.high}"
        if self.low is not None:
            return f"{self.low}+"
        if self.high is not None:
            return f"under {self.high}"
        return ""


class Lead(BaseModel):
    company: str
    website: str
    domain: str = ""
    overall: Tri = Tri.UNKNOWN
    disposition: str = "needs_review"
    criteria: list[CriterionResult] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    owner_name: FieldValue = Field(default_factory=FieldValue)
    email: FieldValue = Field(default_factory=FieldValue)
    phone: FieldValue = Field(default_factory=FieldValue)
    age: FieldValue = Field(default_factory=FieldValue)
    employees: FieldValue = Field(default_factory=FieldValue)
    company_email: FieldValue = Field(default_factory=FieldValue)
    email_candidates: list[str] = Field(default_factory=list)
    freshness: Freshness = Field(default_factory=Freshness)
    gaps: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    events: list[SourceEvent] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    npn: str | None = None
    license_issue_date: str | None = None
    state_hint: str | None = None
    city_hint: str | None = None
    license_state: str | None = None
    pages_fetched: int = 0
    error: str | None = None

    def field(self, name: str) -> FieldValue:
        return getattr(self, name)

    def missing(self) -> set[str]:
        missing: set[str] = set()
        for name in ("owner_name", "email", "phone", "age", "employees"):
            if self.field(name).blank():
                missing.add(name)
        return missing
