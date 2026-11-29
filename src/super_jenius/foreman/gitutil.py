"""Git checkpoints inside the project foreman created. Never the repo you launched it from."""

from __future__ import annotations

import subprocess
from pathlib import Path


def _run(workdir: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=workdir,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} failed")
    return completed.stdout.strip()


def init_repo(workdir: Path) -> None:
    workdir.mkdir(parents=True, exist_ok=True)
    _run(workdir, "init")
    _run(workdir, "config", "user.email", "foreman@super-jenius.local")
    _run(workdir, "config", "user.name", "Foreman")


def commit_all(workdir: Path, message: str) -> str | None:
    _run(workdir, "add", "-A")
    status = _run(workdir, "status", "--porcelain")
    if not status.strip():
        return head(workdir) if _has_commit(workdir) else None
    _run(workdir, "commit", "-m", message)
    return head(workdir)


def head(workdir: Path) -> str:
    return _run(workdir, "rev-parse", "HEAD")


def reset_hard(workdir: Path, revision: str) -> None:
    _run(workdir, "reset", "--hard", revision)


def _has_commit(workdir: Path) -> bool:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=workdir,
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode == 0
