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
