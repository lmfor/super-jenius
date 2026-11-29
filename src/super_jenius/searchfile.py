"""The requirements file in the home folder: ~/super-jenius-search.yaml.

Bootstrap and `sleuth search` create it. They never overwrite a file that is
already there.
"""

from __future__ import annotations

from pathlib import Path

from super_jenius.keysfile import open_editor
from super_jenius.paths import package_data

SEARCH_FILE_NAME = "super-jenius-search.yaml"


def search_file_path() -> Path:
    return Path.home() / SEARCH_FILE_NAME


def template_text() -> str:
    text = package_data("search.yaml.example").read_text(encoding="utf-8")
    if not text.endswith("\n"):
        text += "\n"
    return text


def ensure_search_file() -> Path:
    """Create the home requirements file when it is missing. Never overwrite one."""
    path = search_file_path()
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template_text(), encoding="utf-8")
    return path


def open_search_file(*, edit: bool = True) -> tuple[Path, bool]:
    path = ensure_search_file()
    opened = False
    if edit:
        try:
            opened = open_editor(path)
        except OSError:
            opened = False
    return path, opened
