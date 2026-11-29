"""Home requirements file, label numbers, state check, and the hunt no-key line."""

from super_jenius.doctor import sleuth_report
from super_jenius.paths import default_criteria_path
from super_jenius.searchfile import ensure_search_file, open_search_file
from super_jenius.settings import Settings
from super_jenius.sleuth.criteria import load_criteria, requirements_summary
from super_jenius.sleuth.export import LEAD_COLUMNS, load_input_csv
from super_jenius.sleuth.models import FieldStatus, FieldValue, SourceEvent
from super_jenius.sleuth.qualify import PageText, evaluate, qualify_employees, qualify_location
from super_jenius.sleuth.search import NO_SEARCH_KEY_MESSAGE, discovery_queries, hunt_needs_search_key
from super_jenius.sleuth.models import Tri


def _blank_settings() -> Settings:
    return Settings(
        xai_api_key=None,
        anthropic_api_key=None,
        openai_api_key=None,
        llm_provider=None,
        llm_model=None,
        serper_api_key=None,
        brave_api_key=None,
        serpapi_api_key=None,
        google_cse_key=None,
        google_cse_cx=None,
        hunter_api_key=None,
        enrichso_api_key=None,
        fullenrich_api_key=None,
        apollo_api_key=None,
        pdl_api_key=None,
        millionverifier_api_key=None,
        zerobounce_api_key=None,
        neverbounce_api_key=None,
        reoon_api_key=None,
        google_places_api_key=None,
        opencorporates_api_token=None,
        costs={},
        foreman_builder=None,
        foreman_webhook_url=None,
        foreman_max_iterations=8,
        foreman_stuck_after=3,
        foreman_max_usd=None,
        foreman_usd_per_supervisor_call=None,
    )


def test_search_file_is_created_once_and_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = ensure_search_file()
    text = path.read_text(encoding="utf-8")
    assert path.name == "super-jenius-search.yaml"
    assert "niche:" in text
    assert "min_employees: 5" in text
    assert "max_employees: 100" in text
    assert "max_owner_age: 50" in text
    assert "states: []" in text
    edited = "niche:\n  - annuity\nmin_employees: 10\nmax_employees: 50\nmax_owner_age: 40\nstates: [TX]\n"
    path.write_text(edited, encoding="utf-8")
    assert ensure_search_file().read_text(encoding="utf-8") == edited
    again, opened = open_search_file(edit=False)
    assert opened is False
    assert again.read_text(encoding="utf-8") == edited


def test_criteria_precedence_and_numbers_in_labels(tmp_path, monkeypatch):
    home = tmp_path / "home"
    work = tmp_path / "work"
    home.mkdir()
    work.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(work)
    builtin, = [default_criteria_path()]
    assert builtin.name == "mortgage-protection.yaml"
    assert load_criteria(builtin).spec("employees_5_to_100").max == 100

    home_file = home / "super-jenius-search.yaml"
    home_file.write_text(
        "niche:\n  - annuity\nmin_employees: 10\nmax_employees: 50\nmax_owner_age: 40\nstates: [TX]\n",
        encoding="utf-8",
    )
    chosen = default_criteria_path()
    assert chosen == home_file
    criteria = load_criteria(chosen)
    assert criteria.target_phrases == ["annuity"]
    assert criteria.states == ["TX"]
    assert criteria.spec("employees_5_to_100").label == "10 to 50 employees"
    assert criteria.spec("owner_under_50").label == "Owner, founder, or CEO is under 40"
    assert "in_states" in criteria.required
    assert "5 to 100" not in requirements_summary(criteria)

    config = work / "config"
    config.mkdir()
    local = config / "mine.yaml"
    local.write_text(
        "niche:\n  - final expense\nmin_employees: 2\nmax_employees: 20\nmax_owner_age: 60\nstates: []\n",
        encoding="utf-8",
    )
    assert default_criteria_path().resolve() == local.resolve()
    flagged = work / "flag.yaml"
    flagged.write_text("niche:\n  - iul\nmin_employees: 8\nmax_employees: 12\nmax_owner_age: 45\nstates: [CA]\n", encoding="utf-8")
    explicit = load_criteria(flagged)
    assert explicit.spec("employees_5_to_100").max == 12
    assert explicit.states == ["CA"]

    page = PageText(url="https://agency.example/", title="Annuity", text="We specialize in annuity planning. Our team of 12.", headings="Annuity")
    employees = FieldValue(value="12", status=FieldStatus.FOUND, confidence=0.8, source="website", note="The page says team of 12.")
    results, _overall, _disposition = evaluate(criteria, [page], "agency.example", employees, None, state_hint="TX")
    staff = next(item for item in results if item.id == "employees_5_to_100")
    age = next(item for item in results if item.id == "owner_under_50")
    assert staff.label == "10 to 50 employees"
    assert "5 to 100" not in staff.label
    assert "5 to 100" not in staff.reason
    assert "5-100" not in staff.reason
    assert staff.status == Tri.PASS
    assert "under 40" in age.label
    assert "employees_criterion" in LEAD_COLUMNS
    assert "age_criterion" in LEAD_COLUMNS
    report = sleuth_report(_blank_settings())
    assert "config/mine.yaml" in report
    assert "2 to 20 employees" in report
    assert "states anywhere" in report


def test_employee_label_uses_the_numbers_you_set():
    found = FieldValue(value="12", status=FieldStatus.FOUND, confidence=0.8, note="team of 12")
    result = qualify_employees(found, 10, 50)
    assert result.label == "10 to 50 employees"
    assert "5 to 100" not in result.reason


def test_states_check_pass_fail_unknown_and_skip():
    texas = [PageText(url="https://a.example/", title="A", text="Office: Amarillo, TX.", headings="")]
    california = [PageText(url="https://b.example/", title="B", text="Office: Visalia, CA.", headings="")]
    nowhere = [PageText(url="https://c.example/", title="C", text="We help families with insurance.", headings="")]
    template = [PageText(url="https://d.example/", title="D", text="123 Insurance Ave, Suite 500 Dallas, TX 75201", headings="")]
    assert qualify_location(texas, []) is None
    assert qualify_location(texas, ["TX"]).status == Tri.PASS
    assert qualify_location(california, ["TX"]).status == Tri.FAIL
    assert "CA" in qualify_location(california, ["TX"]).reason
    assert qualify_location(nowhere, ["TX"]).status == Tri.UNKNOWN
    assert qualify_location(template, ["CA"]).status == Tri.UNKNOWN
    licensed = qualify_location(nowhere, ["TX"], license_state="TX")
    assert licensed.status == Tri.PASS
    # A license in another state is not, by itself, proof of where they live.
    assert qualify_location(nowhere, ["TX"], license_state="CA").status == Tri.UNKNOWN
    queries = discovery_queries(["mortgage protection"], ["TX"])
    assert any("Texas" in query for query in queries)
    assert "Texas" not in discovery_queries(["mortgage protection"], [])[0]


def test_messy_csv_headers(tmp_path):
    path = tmp_path / "leads.csv"
    path.write_text(
        "Company,Website,Owner Name,Email Address\n"
        "Acme Agency,https://acme.example,Ada Lovelace,ada@acme.example\n",
        encoding="utf-8",
    )
    leads = load_input_csv(path)
    assert leads[0].company == "Acme Agency"
    assert leads[0].website == "https://acme.example"
    assert leads[0].owner_name.value == "Ada Lovelace"
    assert leads[0].owner_name.locked
    assert leads[0].email.value == "ada@acme.example"


def test_hunt_without_a_search_key_is_one_clean_line(monkeypatch):
    from typer.testing import CliRunner

    from super_jenius.sleuth.cli import app

    monkeypatch.setattr("super_jenius.sleuth.cli.load_settings", _blank_settings)

    async def nothing(*args, **kwargs):
        return [], [SourceEvent(source="duckduckgo", calls=1, error="DuckDuckGo asked for a human check (captcha).")]

    monkeypatch.setattr("super_jenius.sleuth.cli.discover_leads", nothing)
    result = CliRunner().invoke(app, ["hunt", "--limit", "5"])
    assert result.exit_code == 1
    assert NO_SEARCH_KEY_MESSAGE in result.stdout
    assert result.stdout.count(NO_SEARCH_KEY_MESSAGE) == 1
    assert "Traceback" not in result.stdout
    assert "Traceback" not in (result.stderr or "")
    assert hunt_needs_search_key(_blank_settings(), [])
    with_key = Settings(**{**_blank_settings().__dict__, "serper_api_key": "present"})
    assert with_key.search_backend() == "serper"
    assert hunt_needs_search_key(with_key, []) is False
