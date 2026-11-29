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

    def spec(self, criterion_id: str) -> CriterionSpec | None:
        for item in self.criteria:
            if item.id == criterion_id:
                return item
        return None


def load_criteria(path: Path) -> Criteria:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} is not a criteria mapping")
    return Criteria.model_validate(raw)
