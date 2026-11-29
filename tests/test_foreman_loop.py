import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from super_jenius.foreman.builders import StubBuilder
from super_jenius.foreman.loop import run_loop
from super_jenius.foreman.models import CheckResult, Decision, DecisionKind, Spec
from super_jenius.foreman.spec import parse_spec
from super_jenius.foreman.supervisor import StubSupervisor
from super_jenius.paths import package_data


SPEC = parse_spec(package_data("foreman_demo_spec.md").read_text(encoding="utf-8"))


def test_stub_loop_changes_strategy_then_goes_green(tmp_path: Path):
    result = run_loop(
        SPEC,
        tmp_path / "tip",
        StubSupervisor(),
        StubBuilder(),
        max_iterations=6,
        stuck_after=2,
        max_strategy_changes=2,
        builder_timeout=10,
        check_timeout=20,
    )
    assert result.status == "done"
    assert result.iterations >= 3
    decisions = [turn.decision for turn in result.turns]
    assert "strategy_change" in decisions
    assert decisions[-1] == "done"
    text = (tmp_path / "tip" / "tip.py").read_text(encoding="utf-8")
    assert "return int" in text
    assert (tmp_path / "tip" / ".foreman" / "transcript.jsonl").exists()
    assert result.last_commit


class _ScriptBuilder:
    def __init__(self, steps: list[str]):
        self.steps = steps
        self.i = 0

    def run(self, workdir: Path, instruction: str, timeout: int = 30):
        kind = self.steps[min(self.i, len(self.steps) - 1)]
        self.i += 1
        if "DIFFERENT APPROACH" in instruction.upper():
            kind = "good"
        path = workdir / "tip.py"
        if kind == "good":
            path.write_text("def tip(bill, percent):\n    return int(bill * percent / 100 + 0.5)\n", encoding="utf-8")
        else:
            path.write_text("def tip(bill, percent):\n    return 'nope'\n", encoding="utf-8")
        from super_jenius.foreman.models import BuilderResult

        return BuilderResult(ok=True, output=kind)


class _RefactorSupervisor:
    """First green is a checkpoint, not the end. The next tries break it."""

    def __init__(self):
        self.greens = 0

    def plan(self, spec: Spec) -> str:
        return "two passes"

    def instruct(self, spec: Spec, history: str) -> str:
        if self.greens == 0:
            return "write the function"
        return "refactor it"

    def critique(self, checks: CheckResult) -> Decision:
        if checks.ok:
            self.greens += 1
            if self.greens == 1:
                return Decision(kind=DecisionKind.FIX, reason="Checkpoint. Try a refactor next.")
            return Decision(kind=DecisionKind.DONE, reason="Checks passed after the revert.")
        return Decision(kind=DecisionKind.FIX, reason="Red.")


def test_revert_to_last_green(tmp_path: Path):
    result = run_loop(
        SPEC,
        tmp_path / "tip",
        _RefactorSupervisor(),
        _ScriptBuilder(["good", "bad", "bad", "good"]),
        max_iterations=6,
        stuck_after=2,
        max_strategy_changes=2,
        check_timeout=20,
    )
    assert result.status == "done"
    assert any("Reverted to" in turn.reason for turn in result.turns)
    assert "return int" in (tmp_path / "tip" / "tip.py").read_text(encoding="utf-8")


def test_iteration_budget_escalates_to_stuck(tmp_path: Path):
    result = run_loop(
        SPEC,
        tmp_path / "tip",
        StubSupervisor(),
        StubBuilder(),
        max_iterations=1,
        stuck_after=5,
        check_timeout=20,
    )
    assert result.status == "stuck"
    assert result.iterations == 1


def test_spend_cap(tmp_path: Path):
    result = run_loop(
        SPEC,
        tmp_path / "tip",
        StubSupervisor(),
        StubBuilder(),
        max_iterations=5,
        stuck_after=9,
        usd_per_call=1.0,
        max_usd=0.5,
        check_timeout=20,
    )
    assert result.status == "escalated"
    assert result.iterations == 0


class _Handler(BaseHTTPRequestHandler):
    body = b""

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        _Handler.body = self.rfile.read(length)
        self.send_response(204)
        self.end_headers()

    def log_message(self, format, *args):
        return


def test_webhook_fires_on_done(tmp_path: Path):
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        result = run_loop(
            SPEC,
            tmp_path / "tip",
            StubSupervisor(),
            StubBuilder(),
            max_iterations=6,
            stuck_after=2,
            webhook=f"http://127.0.0.1:{port}/hook",
            check_timeout=20,
        )
    finally:
        server.shutdown()
    assert result.status == "done"
    payload = json.loads(_Handler.body.decode())
    assert payload["tool"] == "foreman"
    assert payload["status"] == "done"
