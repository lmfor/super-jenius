from super_jenius.doctor import foreman_report, sleuth_report
from super_jenius.paths import package_data
from super_jenius.sleuth.criteria import load_criteria
from super_jenius.sleuth.export import LEAD_COLUMNS, lead_row, load_input_csv
from super_jenius.sleuth.models import FieldStatus, FieldValue, Lead
from super_jenius.sleuth.pipeline import apply_field
from super_jenius.settings import Settings


def test_criteria_file_has_the_four_gates():
    criteria = load_criteria(package_data("mortgage-protection.yaml"))
    assert criteria.required == [
        "independent",
        "specializes_mortgage_protection",
        "employees_5_to_100",
        "owner_under_50",
    ]
    assert "mortgage protection" in criteria.target_phrases


def test_input_csv_locks_filled_cells_and_skips_blanks(tmp_path):
    path = tmp_path / "leads.csv"
    path.write_text(
        "company,website,owner_name,email\n"
        "Mires Agency,https://mires-agency.com/,Alek Mires,\n",
        encoding="utf-8",
    )
    leads = load_input_csv(path)
    assert leads[0].owner_name.locked
    assert leads[0].owner_name.value == "Alek Mires"
    assert leads[0].email.blank()
    assert apply_field(leads[0], "owner_name", "Someone Else", 0.9, "website", None, "nope") is False
    assert leads[0].owner_name.value == "Alek Mires"
    assert apply_field(leads[0], "email", "a@mires-agency.com", 0.8, "website", "https://mires-agency.com/", "on the site")
    assert leads[0].email.value == "a@mires-agency.com"


def test_lead_row_has_evidence_and_status_columns():
    lead = Lead(company="A", website="https://a.example")
    lead.email = FieldValue(value="a@a.example", status=FieldStatus.FOUND, confidence=0.8, source="website")
    row = lead_row(lead)
    for column in ("evidence", "email_status", "email_source", "age_note", "disposition", "next_actions"):
        assert column in LEAD_COLUMNS
        assert column in row


def test_doctor_prints_the_env_lines():
    settings = Settings(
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
    report = sleuth_report(settings)
    assert "HUNTER_API_KEY=" in report
    assert "NAIC" in report
    assert "NIPR" in report
    assert "Texas" in report
    foreman = foreman_report(settings)
    assert "foreman demo" in foreman
    assert "Replit" in foreman
    assert "claude" in foreman.lower()
