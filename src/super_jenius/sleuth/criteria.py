"""Load the niche file. The mortgage-protection one ships as the example."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class CriterionSpec(BaseModel):
    id: str
    label: str
    description: str = ""
    min: int | None = None
    max: int | None = None
    max_age: int | None = None


class Criteria(BaseModel):
    name: str
    description: str = ""
    target_phrases: list[str] = Field(default_factory=lambda: ["mortgage protection"])
    criteria: list[CriterionSpec]
    required: list[str]
    # Two-letter codes. Empty means the location check is skipped.
    states: list[str] = Field(default_factory=list)

    def spec(self, criterion_id: str) -> CriterionSpec | None:
        for item in self.criteria:
            if item.id == criterion_id:
                return item
        return None


def _clean_states(raw) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    found: list[str] = []
    for item in raw:
        code = str(item).strip().upper()
        if code and code not in found:
            found.append(code)
    return found


def criteria_from_simple(raw: dict) -> Criteria:
    """Turn the short home file into the criteria the rest of sleuth already uses.

    Frank edits niche, staff size, max age, and states. He does not edit ids.
    """
    phrases = raw.get("niche") or raw.get("niche_phrases") or ["mortgage protection"]
    if isinstance(phrases, str):
        phrases = [phrases]
    phrases = [str(item).strip() for item in phrases if str(item).strip()]
    if not phrases:
        phrases = ["mortgage protection"]
    low = int(raw.get("min_employees", 5))
    high = int(raw.get("max_employees", 100))
    max_age = int(raw.get("max_owner_age", 50))
    states = _clean_states(raw.get("states"))
    phrase = phrases[0]
    required = [
        "independent",
        "specializes_mortgage_protection",
        "employees_5_to_100",
        "owner_under_50",
    ]
    if states:
        required.append("in_states")
    return Criteria(
        name="your-search",
        description=f"{phrase}, {low} to {high} employees, owner under {max_age}.",
        target_phrases=phrases,
        states=states,
        criteria=[
            CriterionSpec(
                id="independent",
                label="Independently owned, not captive",
                description="They can sell more than one carrier.",
            ),
            CriterionSpec(
                id="specializes_mortgage_protection",
                label=f"Specializes in {phrase}",
                description="The niche phrase is a specialty, not one stray mention.",
            ),
            CriterionSpec(
                id="employees_5_to_100",
                label=f"{low} to {high} employees",
                description="A missing headcount stays UNKNOWN. It is not a no.",
                min=low,
                max=high,
            ),
            CriterionSpec(
                id="owner_under_50",
                label=f"Owner, founder, or CEO is under {max_age}",
                description="A license date is a floor, not a birthday.",
                max_age=max_age,
            ),
        ],
        required=required,
    )


def load_criteria(path: Path) -> Criteria:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} is not a criteria file. Expected niche, min_employees, max_employees, max_owner_age, and states.")
    if "criteria" in raw and "required" in raw:
        criteria = Criteria.model_validate(raw)
        criteria.states = _clean_states(criteria.states)
    else:
        criteria = criteria_from_simple(raw)
    if criteria.states and "in_states" not in criteria.required:
        criteria.required.append("in_states")
    return criteria


def requirements_summary(criteria: Criteria) -> str:
    phrase = ", ".join(criteria.target_phrases) or "mortgage protection"
    employees = criteria.spec("employees_5_to_100")
    age = criteria.spec("owner_under_50")
    low = employees.min if employees and employees.min is not None else 5
    high = employees.max if employees and employees.max is not None else 100
    max_age = age.max_age if age and age.max_age is not None else 50
    where = ", ".join(criteria.states) if criteria.states else "anywhere"
    return f"{phrase}; {low} to {high} employees; owner under {max_age}; states {where}"
