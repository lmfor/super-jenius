"""Home keys file: it loads, a re-run does not wipe it, and values are never printed."""

from pathlib import Path

from typer.testing import CliRunner

from super_jenius.doctor import sleuth_report
from super_jenius.foreman.cli import app as foreman_app
from super_jenius.keysfile import ensure_keys_file, open_keys_file
from super_jenius.paths import package_data
from super_jenius.settings import load_settings
from super_jenius.sleuth.cli import app as sleuth_app

SECRET = "pdl-secret-do-not-print"


def _home_and_work(tmp_path, monkeypatch):
    home = tmp_path / "home"
    work = tmp_path / "elsewhere"
    home.mkdir()
    work.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(work)
    monkeypatch.delenv("PDL_API_KEY", raising=False)
    monkeypatch.delenv("EDITOR", raising=False)
    return home, work


def test_repo_example_matches_the_packaged_template():
    root = Path(__file__).resolve().parents[1] / "keys.env.example"
    packaged = package_data("keys.env.example").read_text(encoding="utf-8")
    assert root.read_text(encoding="utf-8") == packaged
    assert "PDL_API_KEY=" in packaged
    assert "https://www.peopledatalabs.com/" in packaged
    assert "SERPER_API_KEY=" in packaged
    assert "XAI_API_KEY=" in packaged


def test_home_file_loads_from_another_directory_and_value_is_not_printed(tmp_path, monkeypatch):
    home, _work = _home_and_work(tmp_path, monkeypatch)
    path = home / "super-jenius-keys.env"
    path.write_text(f"PDL_API_KEY={SECRET}\n", encoding="utf-8")
    settings = load_settings()
    assert settings.pdl_api_key == SECRET
    report = sleuth_report()
    assert str(path) in report
    assert SECRET not in report
    assert f"PDL_API_KEY={SECRET}" not in report
    pdl_lines = [line for line in report.splitlines() if "PDL_API_KEY" in line]
    assert any("set" in line and "not set" not in line.lower() for line in pdl_lines)


def test_local_env_overrides_home_file_and_shell_overrides_both(tmp_path, monkeypatch):
    home, work = _home_and_work(tmp_path, monkeypatch)
    (home / "super-jenius-keys.env").write_text("PDL_API_KEY=from-home\n", encoding="utf-8")
    (work / ".env").write_text("PDL_API_KEY=from-local\n", encoding="utf-8")
    assert load_settings().pdl_api_key == "from-local"
    monkeypatch.setenv("PDL_API_KEY", "from-shell")
    assert load_settings().pdl_api_key == "from-shell"


def test_ensure_writes_a_blank_template_and_never_overwrites_keys(tmp_path, monkeypatch):
    home, _work = _home_and_work(tmp_path, monkeypatch)
    path = ensure_keys_file()
    assert path == home / "super-jenius-keys.env"
    text = path.read_text(encoding="utf-8")
    assert "PDL_API_KEY=" in text
    assert "APOLLO_API_KEY=" in text
    for line in text.splitlines():
        if line.startswith("PDL_API_KEY="):
            assert line.strip() == "PDL_API_KEY="
    original = f"PDL_API_KEY={SECRET}\n# my note\n"
    path.write_text(original, encoding="utf-8")
    assert ensure_keys_file() == path
    assert path.read_text(encoding="utf-8") == original
    again, opened = open_keys_file(edit=False)
    assert opened is False
    assert again.read_text(encoding="utf-8") == original


def test_editor_failure_still_returns_the_path(tmp_path, monkeypatch):
    home, _work = _home_and_work(tmp_path, monkeypatch)
    monkeypatch.setattr("super_jenius.keysfile._run", lambda *args, **kwargs: False)
    path, opened = open_keys_file(edit=True)
    assert opened is False
    assert path == home / "super-jenius-keys.env"
    assert path.is_file()


def test_keys_commands_print_the_path_and_not_the_secret(tmp_path, monkeypatch):
    home, _work = _home_and_work(tmp_path, monkeypatch)
    runner = CliRunner()
    created = runner.invoke(sleuth_app, ["keys", "--no-edit"])
    assert created.exit_code == 0
    path = home / "super-jenius-keys.env"
    assert str(path) in created.stdout
    path.write_text(f"PDL_API_KEY={SECRET}\nAPOLLO_API_KEY=\n", encoding="utf-8")
    shown = runner.invoke(sleuth_app, ["keys", "--no-edit"])
    foreman = runner.invoke(foreman_app, ["keys", "--no-edit"])
    assert shown.exit_code == 0
    assert foreman.exit_code == 0
    assert str(path) in shown.stdout
    assert str(path) in foreman.stdout
    assert SECRET not in shown.stdout
    assert SECRET not in foreman.stdout
    assert path.read_text(encoding="utf-8").startswith(f"PDL_API_KEY={SECRET}\n")
