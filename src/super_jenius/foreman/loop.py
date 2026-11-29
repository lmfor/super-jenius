"""Plan, tell the builder, run the checks, keep the last green commit, change strategy when stuck."""

from __future__ import annotations

import json
from pathlib import Path

from super_jenius.foreman import gitutil
from super_jenius.foreman.models import CheckResult, Decision, DecisionKind, LoopResult, Spec, Turn
from super_jenius.foreman.notify import notify
from super_jenius.foreman.verify import run_checks, smoke_screenshot


def run_loop(
    spec: Spec,
    workdir: Path,
    supervisor,
    builder,
    *,
    max_iterations: int = 8,
    stuck_after: int = 3,
    max_strategy_changes: int = 2,
    webhook: str | None = None,
    usd_per_call: float | None = None,
    max_usd: float | None = None,
    check_timeout: int = 180,
    builder_timeout: int = 1800,
) -> LoopResult:
    workdir.mkdir(parents=True, exist_ok=True)
    gitutil.init_repo(workdir)
    log_path = workdir / ".foreman" / "transcript.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    (workdir / ".foreman" / "spec.md").write_text(spec.body, encoding="utf-8")

    last_green: str | None = None
    failure_sig: str | None = None
    failure_count = 0
    strategy_changes = 0
    force_strategy = False
    spent_calls = 0
    spent_usd = 0.0
    turns: list[Turn] = []
    history = "PLAN: " + supervisor.plan(spec) + "\n"
    status = "stuck"
    summary = "Hit the iteration cap."

    for iteration in range(1, max_iterations + 1):
        if max_usd is not None and usd_per_call is not None and spent_usd + usd_per_call > max_usd:
            status = "escalated"
            summary = f"Spend cap ${max_usd:.2f} would be exceeded (spent ${spent_usd:.2f}, next call ${usd_per_call:.2f})."
            break

        base = supervisor.instruct(spec, history)
        if force_strategy:
            instruction = "DIFFERENT APPROACH. The last approach failed the same way. Do not repeat it. " + base
            force_strategy = False
            forced = True
        else:
            instruction = base
            forced = False

        spent_calls += 1
        if usd_per_call is not None:
            spent_usd += usd_per_call

        built = builder.run(workdir, instruction, builder_timeout)
        checks = run_checks(spec, workdir, timeout=check_timeout)
        screenshot: Path | None = None
        smoke_note = ""
        if spec.smoke_url and checks.ok:
            screenshot = workdir / ".foreman" / f"smoke-{iteration}.png"
            smoke_note = smoke_screenshot(spec.smoke_url, screenshot) or f"screenshot {screenshot.name}"
            if smoke_note.startswith("playwright"):
                checks = CheckResult(
                    ok=checks.ok,
                    signature=checks.signature,
                    output=checks.output + "\nSMOKE: " + smoke_note,
                    commands=checks.commands,
                )

        decision = _critique(supervisor, checks, screenshot if screenshot and screenshot.exists() else None)
        reason = decision.reason
        commit: str | None = None

        if checks.ok:
            failure_count = 0
            failure_sig = None
            commit = gitutil.commit_all(workdir, f"foreman: green iteration {iteration} — {spec.title}")
            last_green = commit or last_green
            if decision.kind == DecisionKind.DONE:
                status = "done"
                summary = f"Checks passed on iteration {iteration}."
                reason = decision.reason or "Checks passed."
            else:
                reason = decision.reason or "Checks passed. Supervisor wants another pass."
        else:
            if checks.signature == failure_sig:
                failure_count += 1
            else:
                failure_sig = checks.signature
                failure_count = 1
            if failure_count >= stuck_after and decision.kind != DecisionKind.ESCALATE:
                decision = Decision(
                    kind=DecisionKind.STRATEGY,
                    reason=f"Same failure {failure_count} times. Forcing a different approach.",
                )
                reason = decision.reason
            if decision.kind == DecisionKind.STRATEGY:
                strategy_changes += 1
                if strategy_changes > max_strategy_changes:
                    status = "escalated"
                    summary = f"Changed strategy {strategy_changes} times and it is still red."
                    _record(turns, log_path, iteration, instruction, built.output, checks, decision.kind.value, reason, commit)
                    break
                if last_green:
                    gitutil.reset_hard(workdir, last_green)
                    reason += f" Reverted to {last_green[:8]}."
                force_strategy = True
            elif decision.kind == DecisionKind.ESCALATE:
                status = "escalated"
                summary = reason or "Supervisor escalated."
                _record(turns, log_path, iteration, instruction, built.output, checks, decision.kind.value, reason, commit)
                break

        history += (
            f"\n## iteration {iteration}\n"
            f"instruction: {instruction}\n"
            f"builder: {built.output[:1500]}\n"
            f"checks_ok: {checks.ok}\n"
            f"{checks.output[:1500]}\n"
            f"decision: {decision.kind.value} {reason}\n"
        )
        if forced:
            history += "(this instruction was a forced strategy change)\n"
        if smoke_note:
            history += f"smoke: {smoke_note}\n"
        _record(turns, log_path, iteration, instruction, built.output, checks, decision.kind.value, reason, commit)
        if status == "done":
            break
    else:
        status = "stuck"
        summary = f"Still red after {max_iterations} iterations."

    result = LoopResult(
        status=status,
        iterations=len(turns),
        workdir=str(workdir),
        summary=summary,
        turns=turns,
        last_commit=last_green,
        spent_calls=spent_calls,
        spent_usd=spent_usd,
    )
    (workdir / ".foreman" / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    problem = notify(
        webhook,
        {
            "tool": "foreman",
            "status": result.status,
            "project": spec.title,
            "summary": result.summary,
            "iterations": result.iterations,
            "workdir": result.workdir,
        },
    )
    if problem:
        result.summary += " " + problem
    return result


def _critique(supervisor, checks: CheckResult, image: Path | None) -> Decision:
    critique = getattr(supervisor, "critique", None)
    if critique is None:
        return Decision(kind=DecisionKind.FIX, reason="Supervisor has no critique method.")
    try:
        return critique(checks, image)
    except TypeError:
        return critique(checks)


def _record(turns, log_path: Path, iteration, instruction, builder_output, checks, decision, reason, commit) -> None:
    turn = Turn(
        iteration=iteration,
        instruction=instruction,
        builder_output=(builder_output or "")[:2000],
        checks_ok=checks.ok,
        checks_output=checks.output[:2000],
        decision=decision,
        reason=reason,
        commit=commit,
    )
    turns.append(turn)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(turn.model_dump_json() + "\n")
