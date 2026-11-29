"""The supervisor only decides. It does not edit files.

The stub one is deterministic so `foreman demo` runs with no key.
The live one is Grok, Claude, or GPT, whichever key you set.
"""

from __future__ import annotations

import asyncio

from super_jenius.foreman.models import CheckResult, Decision, DecisionKind, Spec
from super_jenius.llm import LLM, parse_json_block
from super_jenius.settings import Settings


class StubSupervisor:
    """Says 'fix it' until the loop forces a different approach, then says done when checks pass."""

    name = "stub"

    def plan(self, spec: Spec) -> str:
        return f"Make the checks pass for: {spec.title}. Do the smallest thing that satisfies them."

    def instruct(self, spec: Spec, history: str) -> str:
        if not history:
            return f"Implement {spec.title}. Write the code the checks import."
        return "Fix the failure. Keep the same approach."

    def critique(self, checks: CheckResult) -> Decision:
        if checks.ok:
            return Decision(kind=DecisionKind.DONE, reason="Checks passed.")
        return Decision(kind=DecisionKind.FIX, reason="Checks failed. Try a fix before throwing the approach out.")


class LLMSupervisor:
    def __init__(self, settings: Settings):
        self.llm = LLM(settings)
        self.name = f"{self.llm.provider}:{self.llm.model}"
        self.spec: Spec | None = None

    def plan(self, spec: Spec) -> str:
        self.spec = spec
        return spec.title

    def instruct(self, spec: Spec, history: str) -> str:
        self.spec = spec
        return asyncio.run(self.instruct_async(spec, history, False))

    def critique(self, checks: CheckResult, image=None) -> Decision:
        spec = self.spec or Spec(title="untitled", body="", checks=[])
        return asyncio.run(self.critique_async(spec, checks, image))

    async def instruct_async(self, spec: Spec, history: str, force_strategy: bool) -> str:
        system = (
            "You supervise a coding agent. Reply with JSON: "
            '{"instruction": "...", "reason": "..."}. '
            "The instruction is what the builder should do next. Be specific. "
            "Do not claim the work is done. The checks decide that."
        )
        nudge = ""
        if force_strategy:
            nudge = "The last approach failed the same way too many times. Demand a different approach.\n"
        user = f"{nudge}SPEC:\n{spec.body[:6000]}\n\nHISTORY:\n{history[-6000:]}"
        raw = await self.llm.complete(system, user, max_tokens=800)
        data = parse_json_block(raw)
        text = str(data.get("instruction") or "").strip()
        if force_strategy and "DIFFERENT APPROACH" not in text.upper():
            text = "DIFFERENT APPROACH. " + text
        return text or "DIFFERENT APPROACH. Try another design."

    async def critique_async(self, spec: Spec, checks: CheckResult, image=None) -> Decision:
        if checks.ok:
            return Decision(kind=DecisionKind.DONE, reason="Checks passed.")
        system = (
            "You supervise a coding agent. The checks failed. Reply with JSON: "
            '{"decision": "fix|strategy_change|escalate", "reason": "...", "instruction": "..."}. '
            "Use strategy_change when the approach itself is wrong. Use escalate when you are stuck or the spec is impossible."
        )
        user = f"SPEC:\n{spec.body[:4000]}\n\nCHECKS:\n{checks.output[:4000]}"
        images = [image] if image is not None else None
        raw = await self.llm.complete(system, user, images=images, max_tokens=700)
        data = parse_json_block(raw)
        kind_raw = str(data.get("decision") or "fix").lower()
        kind = {
            "fix": DecisionKind.FIX,
            "strategy_change": DecisionKind.STRATEGY,
            "escalate": DecisionKind.ESCALATE,
            "done": DecisionKind.DONE,
        }.get(kind_raw, DecisionKind.FIX)
        if kind == DecisionKind.DONE and not checks.ok:
            kind = DecisionKind.FIX
        return Decision(
            kind=kind,
            reason=str(data.get("reason") or ""),
            instruction=str(data.get("instruction") or ""),
        )
