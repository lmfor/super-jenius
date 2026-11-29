from datetime import date

from super_jenius.sleuth.age import from_license_issue, from_text, merge_estimates
from super_jenius.sleuth.emailwork import candidate_addresses
from super_jenius.sleuth.evidence import extract_evidence
from super_jenius.sleuth.extract import classify_email, email_matches_name, names_from_text
from super_jenius.sleuth.licenses import token_match
from super_jenius.sleuth.planner import plan
from super_jenius.sleuth.qualify import PageText
from super_jenius.sleuth.scoreboard import SourceTally, tally
from super_jenius.sleuth.models import Lead, SourceEvent
from super_jenius.sleuth.vendors import parse_apollo, parse_hunter, parse_places


def test_license_floor_uses_18_plus_elapsed():
    estimate = from_license_issue(date(2017, 2, 28), today=date(2026, 11, 29))
    assert estimate.low == 27
    assert estimate.high is None
    assert "floor" in estimate.reason.lower() or "not an age" in estimate.reason.lower()


def test_text_age_signals():
    born = from_text(
        "Gabriel Mohr was born in 1990.",
        today=date(2026, 6, 1),
        owner_name="Gabriel Mohr",
    )
    assert born is not None and born.low == 36 and born.high == 36
    # Product copy mentions ages constantly. That is not the owner's age.
    assert from_text("Available if you are 60 years old.", owner_name="Gabriel Mohr") is None
    assert from_text("Class of 2014.", owner_name="Gabriel Mohr") is None
    stated = from_text("Gabriel Mohr is 60 years old.", owner_name="Gabriel Mohr")
    assert stated is not None and stated.low == 60
    grad = from_text("Trisha Benish, class of 2014.", today=date(2026, 6, 1), owner_name="Trisha Benish")
    assert grad is not None and grad.low is not None and grad.high is not None
    assert grad.low <= 34 <= grad.high
    merged = merge_estimates(from_license_issue(date(1998, 1, 1), today=date(2026, 6, 1)), born)
    assert merged is not None
    assert merged.low >= 46


def test_planner_follows_the_hole():
    email_plan, _locked = plan({"email"}, {"hunter", "apollo"})
    phone_plan, _locked = plan({"phone"}, {"google_places", "apollo"})
    age_plan, _locked = plan({"age"}, set())
    assert email_plan[0] == "website"
    assert "hunter" in email_plan
    assert email_plan.index("hunter") < email_plan.index("email_patterns")
    assert phone_plan.index("google_places") < phone_plan.index("apollo")
    assert age_plan[0] == "website"
    assert "texas_license" in age_plan
    assert "hunter" not in age_plan
    only_email_locked, locked = plan({"email"}, set())
    assert "hunter" not in only_email_locked
    assert ("hunter", "HUNTER_API_KEY") in locked


def test_placeholder_emails_and_name_match():
    assert classify_email("you@email.com") is None
    assert classify_email("spouse@email.com") is None
    assert classify_email("info@miresagency.com") == "company"
    assert classify_email("legal@shieldyourmortgage.com") == "company"
    assert classify_email("amires@miresagency.com") == "person"
    assert email_matches_name("amires@miresagency.com", "Alek Mires")
    assert email_matches_name("R.bryant@bigtimeins.com", "Roy Bryant")
    # First name on a different domain is still that person. A different first name is not.
    assert email_matches_name("anthony@tenpointfg.com", "Anthony Buck")
    assert not email_matches_name("jacob@tenpointfg.com", "Anthony Buck")
    assert not email_matches_name("ann@tenpointfg.com", "Anthony Buck")


def test_owner_name_from_real_phrases():
    text = "Meet Roy Bryant Roy is a licensed insurance agent and the owner of Big Time Insurance Agency."
    names = [name for name, _score, _note in names_from_text(text)]
    assert "Roy Bryant" in names
    mohr = "Gabriel Mohr Owner / CEO of Mohr Protection"
    assert any(name == "Gabriel Mohr" for name, _s, _n in names_from_text(mohr))
    brands = names_from_text("MetLife Nationwide Owner of the policy. SBLI AIG Founder rates.")
    assert brands == []


def test_patterns_are_not_marked_found_by_themselves():
    candidates = candidate_addresses("Roy Bryant", "bigtimeins.com")
    assert "roy.bryant@bigtimeins.com" in candidates
    assert "r.bryant@bigtimeins.com" in candidates
    # The function returns strings. Nothing here has a found status.


def test_evidence_keeps_the_quote_and_url():
    pages = [
        PageText(
            url="https://agency.example/mortgage",
            title="Mortgage Protection",
            text="Our specialty is mortgage protection for families who just bought a house.\n\nWe also sell annuities.",
        )
    ]
    quotes = extract_evidence(pages, ["mortgage protection"])
    assert len(quotes) == 1
    assert "mortgage protection" in quotes[0].quote.lower()
    assert quotes[0].url.endswith("/mortgage")


def test_city_state_beats_a_passing_mention_of_another_state():
    from super_jenius.sleuth.extract import state_city_hints

    text = "Licensed in California and 19 other states. Alek Mires, Amarillo, TX."
    state, city = state_city_hints(text)
    assert state == "TX"
    assert city == "Amarillo"


def test_token_match_does_not_hit_ramires():
    assert token_match("ALEK MIRES", "Alek Mires")
    assert not token_match("NANCY RAMIRES", "Mires")
    assert token_match("ALEK MIRES", "Mires")


def test_vendor_parsers_ignore_locked_emails():
    assert parse_hunter({"data": {"email": "a@b.com", "score": 91}})[0].value == "a@b.com"
    assert parse_apollo({"person": {"email": "email_not_unlocked@domain.com"}}) == []
    places = parse_places(
        {"places": [{"websiteUri": "https://mires-agency.com/", "nationalPhoneNumber": "(806) 484-0349"}]},
        "mires-agency.com",
    )
    assert places[0].field == "phone"
    assert parse_places(
        {"places": [{"websiteUri": "https://other.example/", "nationalPhoneNumber": "(806) 484-0349"}]},
        "mires-agency.com",
    ) == []


def test_w2_employees_is_not_a_headcount_and_published_email_is_kept():
    """Ten Point: 'W-2 employees' is a benefits product, and anthony@ is on another domain."""
    from super_jenius.sleuth.extract import ParsedPage, employee_estimate
    from super_jenius.sleuth.pipeline import _from_website

    text = (
        "Anthony Buck is an owner of Ten Point Financial Group, alongside Jake Butcher.\n"
        "anthony@tenpointfg.com\n"
        "Jake Butcher jacob@tenpointfg.com\n"
        "How many W-2 workers do you have?\n"
        "W-2 employees\n"
        "The plan runs through payroll, so it is for workers on a W-2.\n"
        "Your business has at least 10 employees.\n"
    )
    assert employee_estimate(text) is None
    assert employee_estimate("Our team of 12 helps families with mortgage protection.") is not None
    assert employee_estimate("Our team of 12 helps families with mortgage protection.").value == "12"

    page = ParsedPage(
        url="https://www.tenpointfinancialgroup.com/about",
        status=200,
        title="About",
        headings="Anthony Buck Co-Owner",
        text=text,
        emails=["anthony@tenpointfg.com", "jacob@tenpointfg.com"],
        people=[("Anthony Buck", "JSON-LD Co-Owner.")],
    )
    lead = Lead(company="Ten Point Financial Group", website="https://www.tenpointfinancialgroup.com/")
    _from_website(lead, [page], text)
    assert lead.owner_name.value == "Anthony Buck"
    assert lead.email.value == "anthony@tenpointfg.com"
    assert "tenpointfg.com" in lead.email.value
    assert lead.employees.blank()


def test_jsonld_organization_email_is_collected():
    from super_jenius.sleuth.crawl import parse_page

    html = """
    <html><head>
    <script type="application/ld+json">
    {"@type":"FinancialService","email":"anthony@tenpointfg.com",
     "founder":[{"@type":"Person","name":"Anthony Buck","jobTitle":"Co-Owner"}]}
    </script>
    </head><body><p>Anthony Buck, Co-Owner</p></body></html>
    """
    page = parse_page("https://www.tenpointfinancialgroup.com/about", 200, html)
    assert "anthony@tenpointfg.com" in page.emails
    assert any(name == "Anthony Buck" for name, _note in page.people)


def test_common_name_license_needs_corroboration():
    """Shield Your Mortgage: Michael Roberts must not inherit a Horseshoe Bay 1984 license."""
    from super_jenius.sleuth.extract import state_city_hints
    from super_jenius.sleuth.licenses import select_license_rows

    horseshoe = {
        "name": "MICHAEL ROBERTS",
        "npn": "320471",
        "city": "HORSESHOE BAY",
        "state": "TX",
        "license_type": "General Lines Agent",
        "qualification": "Life, Accident, Health & HMO",
        "license_issue_date": "1984-01-06T00:00:00.000",
    }
    newport = {
        "name": "MICHAEL ROBERTS",
        "npn": "1494589",
        "city": "NEWPORT BEACH",
        "state": "CA",
        "license_type": "General Lines Agent",
        "qualification": "Life, Accident, Health & HMO",
        "license_issue_date": "2005-01-21T00:00:00.000",
    }
    dallas_other = {
        "name": "MICHAEL ROBERTS",
        "npn": "1111111",
        "city": "DALLAS",
        "state": "TX",
        "license_type": "General Lines Agent",
        "qualification": "Life",
        "license_issue_date": "2010-01-01T00:00:00.000",
    }
    rows = [horseshoe, newport]
    # The site's only "Dallas, TX" is a template address. It is not a location.
    boilerplate = (
        "Since 2015, we've helped families. Call (831) 243-4832. "
        "ShieldYourMortgage LLC 123 Insurance Ave, Suite 500 Dallas, TX 75201 "
        "National Producer Number (NPN): 12345678"
    )
    assert state_city_hints(boilerplate) == (None, None)

    # Even if a Dallas hint leaked through, Horseshoe Bay is a different city.
    picked, why = select_license_rows(
        rows,
        owner_name="Michael Roberts",
        company="Shield Your Mortgage",
        npn=None,
        state_hint="TX",
        city_hint="Dallas",
        page_text=boilerplate,
    )
    assert picked == []
    assert why == "none"

    # Name alone, no city and no state: several Michaels, bind none.
    picked, why = select_license_rows(
        rows,
        owner_name="Michael Roberts",
        npn=None,
        state_hint=None,
        city_hint=None,
        page_text="Michael Roberts has helped families since 2015. (831) 243-4832",
    )
    assert picked == []
    assert why == "none"

    # Two people in the hinted city: ambiguous, so age stays unknown.
    second_dallas = dict(dallas_other, npn="2222222")
    picked, why = select_license_rows(
        [dallas_other, second_dallas],
        owner_name="Michael Roberts",
        npn=None,
        state_hint="TX",
        city_hint="Dallas",
        page_text="Dallas, TX",
    )
    assert picked == []
    assert why == "ambiguous"

    # Same city binds. A printed NPN binds even when the license city differs.
    amarillo = {
        "name": "ALEK MIRES",
        "npn": "18338061",
        "city": "AMARILLO",
        "state": "TX",
        "license_type": "General Lines Agent",
        "qualification": "Life",
        "license_issue_date": "2017-02-28T00:00:00.000",
    }
    picked, why = select_license_rows(
        [amarillo],
        owner_name="Alek Mires",
        npn=None,
        state_hint="TX",
        city_hint="Amarillo",
        page_text="Alek Mires, Amarillo, TX",
    )
    assert why == "city"
    assert picked[0]["npn"] == "18338061"

    picked, why = select_license_rows(
        rows,
        owner_name="Michael Roberts",
        npn="1494589",
        state_hint="TX",
        city_hint="Dallas",
        page_text=boilerplate,
    )
    assert why == "npn"
    assert picked[0]["npn"] == "1494589"
    assert picked[0]["license_issue_date"].startswith("2005")


def test_terminal_scoreboard_fits_a_hundred_columns():
    from super_jenius.sleuth.scoreboard import render_terminal_scoreboard

    lead = Lead(company="A", website="https://a.example")
    lead.events = [
        SourceEvent(source="website", calls=12, hits=10, fields=22),
        SourceEvent(source="texas_license", calls=10, hits=3, fields=4),
        SourceEvent(
            source="duckduckgo",
            calls=12,
            hits=0,
            error="DuckDuckGo asked for a human check (captcha). Add SERPER_API_KEY or BRAVE_API_KEY.",
        ),
    ]
    rows = tally(
        [lead],
        {},
        skipped={"hunter": "no key. Add HUNTER_API_KEY to .env", "naic_sbs": "manual only"},
    )
    rendered = render_terminal_scoreboard(rows, width=100)
    assert all(len(line) <= 100 for line in rendered.splitlines())
    assert "website" in rendered
    assert "websi…" not in rendered
    assert not any(line.startswith("hunter") for line in rendered.splitlines())
    assert "SUMMARY.md" in rendered
    assert "no calls are hidden" in rendered


def test_scoreboard_cost_per_found_contact():
    lead = Lead(company="A", website="https://a.example")
    lead.events = [
        SourceEvent(source="hunter", calls=4, hits=1, fields=1),
        SourceEvent(source="website", calls=1, hits=1, fields=2),
    ]
    rows = {row.source: row for row in tally([lead], {"hunter": 0.10})}
    assert rows["hunter"].hit_rate == 0.25
    assert rows["hunter"].cost_per_found_contact == 0.4
    assert rows["website"].cost_per_found_contact is None
