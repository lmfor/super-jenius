"""Run the spec's commands. Green means they all exited 0. Nothing else counts."""

from __future__ import annotations

import subprocess
from pathlib import Path

from super_jenius.foreman.models import CheckResult, Spec


def run_checks(spec: Spec, workdir: Path, timeout: int = 180) -> CheckResult:
    if not spec.checks:
        return CheckResult(
            ok=False,
            signature="no checks",
            output="This spec has no check commands. Add some under checks: in the front matter. A build with nothing to prove is not done.",
            commands=[],
        )
    chunks: list[str] = []
    for command in spec.checks:
        try:
            completed = subprocess.run(
                command,
                cwd=workdir,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            output = f"$ {command}\nTIMED OUT after {timeout}s\n{exc.stdout or ''}\n{exc.stderr or ''}"
            chunks.append(output)
            return CheckResult(ok=False, signature=_sig(command, "timeout"), output="\n".join(chunks), commands=spec.checks)
        output = f"$ {command}\nexit {completed.returncode}\n{completed.stdout}{completed.stderr}"
        chunks.append(output)
        if completed.returncode != 0:
            return CheckResult(
                ok=False,
                signature=_sig(command, str(completed.returncode), completed.stderr or completed.stdout),
                output="\n".join(chunks),
                commands=spec.checks,
            )
    return CheckResult(ok=True, signature="ok", output="\n".join(chunks), commands=spec.checks)


def _sig(command: str, code: str, tail: str = "") -> str:
    compact = " ".join((tail or "").split())[-180:]
    return f"{code}|{command}|{compact}"


def smoke_screenshot(url: str, dest: Path) -> str | None:
    """Return an error string, or None when the screenshot was written.

    Playwright is optional. Missing it is a skip, not a failed build.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "playwright is not installed. pip install 'super-jenius[browser]' && playwright install chromium"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.goto(url, timeout=20000, wait_until="domcontentloaded")
            page.screenshot(path=str(dest))
            browser.close()
    except Exception as exc:
        return f"playwright smoke failed: {exc}"
    return None
