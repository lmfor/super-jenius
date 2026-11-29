"""Locate packaged data files. Works after `uv tool install`, not only in a checkout."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path


def package_data(name: str) -> Path:
    path = files("super_jenius.data").joinpath(name)
    return Path(str(path))


def default_criteria_path() -> Path:
    local = Path("config/mortgage-protection.yaml")
    if local.is_file():
        return local
    return package_data("mortgage-protection.yaml")
