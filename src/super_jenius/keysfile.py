"""The one keys file in the home folder: ~/super-jenius-keys.env.

Bootstrap and `sleuth keys` create it. They never overwrite a file that is
already there, so a re-run cannot wipe keys Frank already typed.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

from super_jenius.paths import package_data

KEYS_FILE_NAME = "super-jenius-keys.env"


def keys_file_path() -> Path:
    return Path.home() / KEYS_FILE_NAME


def template_text() -> str:
    text = package_data("keys.env.example").read_text(encoding="utf-8")
    if not text.endswith("\n"):
        text += "\n"
    return text


def ensure_keys_file() -> Path:
    """Create the home keys file when it is missing. Never overwrite an existing one."""
    path = keys_file_path()
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template_text(), encoding="utf-8")
    return path


def open_editor(path: Path) -> bool:
    """Open path in a text editor. False when nothing could be launched."""
    if sys.platform == "darwin":
        return _run(["open", "-t", str(path)], timeout=15, quiet=True)
    editor = os.environ.get("EDITOR", "").strip()
    if editor:
        # A real editor is supposed to stay open. Do not kill it on a timer.
        return _run(shlex.split(editor) + [str(path)], timeout=None, quiet=False)
    # xdg-open is a GUI launcher. On a machine with no display it writes
    # errors and still fails. Swallow that and let the caller print the path.
    return _run(["xdg-open", str(path)], timeout=5, quiet=True)


def open_keys_file(*, edit: bool = True) -> tuple[Path, bool]:
    """Create the file if needed. Return (path, whether an editor was launched)."""
    path = ensure_keys_file()
    opened = False
    if edit:
        try:
            opened = open_editor(path)
        except OSError:
            opened = False
    return path, opened


def _run(cmd: list[str], *, timeout: float | None, quiet: bool = False) -> bool:
    try:
        completed = subprocess.run(
            cmd,
            timeout=timeout,
            check=False,
            stdout=subprocess.DEVNULL if quiet else None,
            stderr=subprocess.DEVNULL if quiet else None,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0
