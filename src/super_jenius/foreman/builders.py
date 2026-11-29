"""Coding agents, behind one method. The stub writes files itself so the loop can be tested.

Replit Agent is not here. It has no headless API key. See the README.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from super_jenius.foreman.models import BuilderResult


class StubBuilder:
    """Writes a broken tip.py until the instruction says DIFFERENT APPROACH."""

    name = "stub"

    def run(self, workdir: Path, instruction: str, timeout: int = 60) -> BuilderResult:
        path = workdir / "tip.py"
        if "DIFFERENT APPROACH" in instruction.upper():
            path.write_text(
                "def tip(bill, percent):\n"
                "    return int(bill * percent / 100 + 0.5)\n",
                encoding="utf-8",
            )
            note = "wrote a rounding implementation"
        else:
            path.write_text(
                "def tip(bill, percent):\n"
                "    return f'{bill}@{percent}'\n",
                encoding="utf-8",
            )
            note = "wrote a version that returns a string"
        return BuilderResult(ok=True, output=note, command=["stub"])


class CLIBuilder:
    def __init__(self, name: str, argv_prefix: list[str]):
        self.name = name
        self.argv_prefix = argv_prefix

    def available(self) -> bool:
        return shutil.which(self.argv_prefix[0]) is not None

    def run(self, workdir: Path, instruction: str, timeout: int = 1800) -> BuilderResult:
        if not self.available():
            return BuilderResult(
                ok=False,
                output=f"{self.argv_prefix[0]} is not on PATH.",
                command=self.argv_prefix,
            )
        command = [*self.argv_prefix, instruction]
        try:
            completed = subprocess.run(
                command,
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired as exc:
            return BuilderResult(ok=False, output=f"timed out after {timeout}s\n{exc.stdout or ''}", command=command)
        output = (completed.stdout or "") + (completed.stderr or "")
        return BuilderResult(ok=completed.returncode == 0, output=output[-8000:], command=command)


def claude_builder() -> CLIBuilder:
    return CLIBuilder("claude", ["claude", "-p", "--dangerously-skip-permissions"])


def codex_builder() -> CLIBuilder:
    return CLIBuilder("codex", ["codex", "exec", "--full-auto", "--skip-git-repo-check"])


def cursor_builder() -> CLIBuilder:
    binary = "agent" if shutil.which("agent") else "cursor-agent"
    return CLIBuilder("cursor", [binary, "-p", "--force", "--trust"])


def aider_builder() -> CLIBuilder:
    return CLIBuilder("aider", ["aider", "--yes", "--no-auto-commits", "--message"])


def available_builders() -> list[CLIBuilder]:
    found = []
    for builder in (claude_builder(), codex_builder(), cursor_builder(), aider_builder()):
        if builder.available():
            found.append(builder)
    return found


def resolve_builder(name: str | None):
    wanted = (name or "").lower()
    if wanted in {"", "auto"}:
        found = available_builders()
        return found[0] if found else StubBuilder()
    if wanted == "stub":
        return StubBuilder()
    mapping = {
        "claude": claude_builder(),
        "codex": codex_builder(),
        "cursor": cursor_builder(),
        "aider": aider_builder(),
    }
    if wanted not in mapping:
        raise SystemExit(f"Unknown builder {name!r}. Use claude, codex, cursor, aider, or stub.")
    builder = mapping[wanted]
    if not builder.available():
        raise SystemExit(f"{builder.name} is not on PATH. Run `foreman doctor`.")
    return builder
