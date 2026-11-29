"""What the supervisor is allowed to decide, and what a builder returns."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field


class DecisionKind(str, Enum):
    FIX = "fix"
    STRATEGY = "strategy_change"
    DONE = "done"
    ESCALATE = "escalate"


class Decision(BaseModel):
    kind: DecisionKind
    reason: str
    instruction: str = ""


class CheckResult(BaseModel):
    ok: bool
    signature: str
    output: str
    commands: list[str] = Field(default_factory=list)


class BuilderResult(BaseModel):
    ok: bool
    output: str
    command: list[str] = Field(default_factory=list)


class Spec(BaseModel):
    title: str
    body: str
    checks: list[str]
    smoke_url: str | None = None
    acceptance: list[str] = Field(default_factory=list)


class Turn(BaseModel):
    iteration: int
    instruction: str
    builder_output: str
    checks_ok: bool
    checks_output: str
    decision: str
    reason: str
    commit: str | None = None


class LoopResult(BaseModel):
    status: str
    iterations: int
    workdir: str
    summary: str
    turns: list[Turn] = Field(default_factory=list)
    last_commit: str | None = None
    spent_calls: int = 0
    spent_usd: float = 0.0


class Supervisor(BaseModel):
    """Protocol stand-in is not used. Supervisors are plain objects with methods."""

    model_config = {"arbitrary_types_allowed": True}


def workdir_of(result: LoopResult) -> Path:
    return Path(result.workdir)
