"""A spec is a markdown file: the goal, the acceptance criteria, and the commands that prove it."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from super_jenius.foreman.models import Spec


def load_spec(path: Path) -> Spec:
    return parse_spec(path.read_text(encoding="utf-8"), fallback_title=path.stem)


def parse_spec(text: str, fallback_title: str = "untitled") -> Spec:
    meta: dict = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            loaded = yaml.safe_load(parts[1]) or {}
            if isinstance(loaded, dict):
                meta = loaded
            body = parts[2]
    checks = [str(item) for item in (meta.get("checks") or [])]
    if not checks:
        checks = _checks_from_body(body)
    title = str(meta.get("title") or _first_heading(body) or fallback_title)
    acceptance = _bullets_under(body, "acceptance")
    smoke = meta.get("smoke_url")
    return Spec(title=title, body=body.strip(), checks=checks, smoke_url=str(smoke) if smoke else None, acceptance=acceptance)


def _first_heading(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _checks_from_body(body: str) -> list[str]:
    lines = body.splitlines()
    collecting = False
    found: list[str] = []
    for line in lines:
        if re.match(r"^#{1,3} checks\b", line.strip(), re.I):
            collecting = True
            continue
        if collecting and line.startswith("#"):
            break
        if not collecting:
            continue
        stripped = line.strip()
        if stripped.startswith(("- ", "* ")):
            command = stripped[2:].strip().strip("`")
            if command.startswith("$ "):
                command = command[2:]
            if command:
                found.append(command)
        fenced = re.fullmatch(r"`([^`]+)`", stripped)
        if fenced:
            found.append(fenced.group(1).strip())
    return found


def _bullets_under(body: str, heading_word: str) -> list[str]:
    lines = body.splitlines()
    collecting = False
    found: list[str] = []
    for line in lines:
        if re.match(rf"^#{{1,3}} .*{heading_word}", line.strip(), re.I):
            collecting = True
            continue
        if collecting and line.startswith("#"):
            break
        if collecting and line.strip().startswith(("- ", "* ")):
            found.append(line.strip()[2:].strip())
    return found


def draft_from_idea(idea: str) -> str:
    title = idea.strip().splitlines()[0][:80]
    return (
        f"---\ntitle: {title}\nchecks: []\n---\n\n"
        f"# Goal\n\n{idea.strip()}\n\n"
        "## Acceptance criteria\n\n"
        "- Fill these in. Foreman will not pretend a blank check is a pass.\n\n"
        "## Checks\n\n"
        "- `python -m compileall .`\n"
    )
