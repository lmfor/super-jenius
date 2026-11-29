"""Locate packaged data files. Works after `uv tool install`, not only in a checkout."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path


def package_data(name: str) -> Path:
    path = files("super_jenius.data").joinpath(name)
    return Path(str(path))


def local_config_yaml() -> Path | None:
    """A yaml file in ./config, when this folder has one.

    `mortgage-protection.yaml` wins if several files are sitting there.
    """
    folder = Path("config")
    if not folder.is_dir():
        return None
    found = sorted(folder.glob("*.yaml")) + sorted(folder.glob("*.yml"))
    if not found:
        return None
    preferred = folder / "mortgage-protection.yaml"
    if preferred in found:
        return preferred
    return found[0]


def default_criteria_path() -> Path:
    """--criteria, then ./config, then ~/super-jenius-search.yaml, then built-in.

    Callers that already have an explicit path should pass that instead.
    """
    from super_jenius.searchfile import search_file_path

    local = local_config_yaml()
    if local is not None:
        return local
    home = search_file_path()
    if home.is_file():
        return home
    return package_data("mortgage-protection.yaml")
