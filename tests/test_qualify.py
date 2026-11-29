from super_jenius.sleuth.models import FieldStatus, FieldValue
from super_jenius.sleuth.qualify import (
    PageText,
    qualify_age,
    qualify_employees,
    qualify_independent,
    qualify_specialty,
    rollup,
)
from super_jenius.sleuth.models import AgeEstimate, Tri


def _page(text: str, title: str = "Agency", url: str = "https://example.com/") -> PageText:
    return PageText(url=url, title=title, text=text, headings=title)


def test_independent_pass_and_captive_domain_fails():
    pages = [_page("We are an independent agency. We shop multiple carriers for mortgage protection.")]
    assert qualify_independent(pages, "mires-agency.com").status == Tri.PASS
    captive = [_page("Mortgage protection from Globe Life.", title="Globe Life")]
    result = qualify_independent(captive, "home.globelifeinsurance.com")
    assert result.status == Tri.FAIL


def test_recruiting_captive_agents_is_not_a_captive_shop():
    text = (
        "Independent mortgage protection brokers. We shop the top carriers. "
        "Captive agent or new to insurance? Join the broker side."
    )
    result = qualify_independent([_page(text, title="Wilkins Oakmont | Mortgage Protection")], "wilkinsoakmont.com")
    assert result.status == Tri.PASS


def test_specialty_tri_state():
    phrase = "mortgage protection"
    assert qualify_specialty([_page("We specialize in mortgage protection.", title="Mortgage Protection")], [phrase]).status == Tri.PASS
    once = qualify_specialty([_page("Ask us about mortgage protection today.")], [phrase])
    assert once.status == Tri.UNKNOWN
    missing = qualify_specialty([_page("We sell auto insurance.")], [phrase])
    assert missing.status == Tri.FAIL


def test_employee_low_confidence_does_not_fail():
    soft = FieldValue(value="1", status=FieldStatus.FOUND, confidence=0.3, note="one name on the about page")
    assert qualify_employees(soft, 5, 100).status == Tri.UNKNOWN
    hard = FieldValue(value="1", status=FieldStatus.FOUND, confidence=0.7, note="The page says they are the only agent.")
    assert qualify_employees(hard, 5, 100).status == Tri.FAIL
    blank = FieldValue()
    assert qualify_employees(blank, 5, 100).status == Tri.UNKNOWN


def test_unknown_is_not_an_overall_fail():
    from super_jenius.sleuth.models import CriterionResult

    results = [
        CriterionResult(id="independent", label="i", status=Tri.PASS, reason=""),
        CriterionResult(id="specializes_mortgage_protection", label="s", status=Tri.PASS, reason=""),
        CriterionResult(id="employees_5_to_100", label="e", status=Tri.UNKNOWN, reason=""),
        CriterionResult(id="owner_under_50", label="a", status=Tri.UNKNOWN, reason=""),
    ]
    assert rollup(results, [item.id for item in results]) == Tri.UNKNOWN
    results[2].status = Tri.FAIL
    assert rollup(results, [item.id for item in results]) == Tri.FAIL


def test_age_floor_does_not_invent_under_50():
    floor = AgeEstimate(low=27, high=None, confidence=0.35, reason="License issued 2017.")
    assert qualify_age(floor, 50).status == Tri.UNKNOWN
    old = AgeEstimate(low=54, high=None, confidence=0.35, reason="License issued 1990.")
    assert qualify_age(old, 50).status == Tri.FAIL
    young = AgeEstimate(low=30, high=36, confidence=0.5, reason="Graduation year.")
    assert qualify_age(young, 50).status == Tri.PASS
