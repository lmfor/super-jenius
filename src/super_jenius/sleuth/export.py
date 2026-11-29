"""CSV and xlsx Frank can open, plus a plain-language summary of what was UNKNOWN."""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from super_jenius.sleuth.models import Lead, Tri
from super_jenius.sleuth.scoreboard import SourceTally

LEAD_COLUMNS = [
    "company",
    "website",
    "disposition",
    "overall",
    "independent",
    "independent_reason",
    "specialty",
    "specialty_reason",
    "employees_criterion",
    "employees_reason",
    "age_criterion",
    "age_reason",
    "evidence",
    "owner_name",
    "owner_name_status",
    "owner_name_confidence",
    "owner_name_source",
    "owner_name_url",
    "owner_name_note",
    "email",
    "email_status",
    "email_confidence",
    "email_source",
    "email_url",
    "email_note",
    "email_candidates",
    "company_email",
    "phone",
    "phone_status",
    "phone_confidence",
    "phone_source",
    "phone_url",
    "phone_note",
    "age_estimate",
    "age_status",
    "age_confidence",
    "age_source",
    "age_url",
    "age_note",
    "employees",
    "employees_status",
    "employees_confidence",
    "employees_source",
    "employees_note",
    "freshness_site",
    "freshness_mx",
    "freshness_person",
    "freshness_license",
    "npn",
    "license_issue_date",
    "gaps",
    "next_actions",
    "pages_fetched",
    "error",
]


def _criterion(lead: Lead, criterion_id: str, part: str) -> str:
    for item in lead.criteria:
        if item.id == criterion_id:
            return item.status.value if part == "status" else item.reason
    return ""


def lead_row(lead: Lead) -> dict[str, str]:
    evidence = " || ".join(f"[{item.url}] {item.quote}" for item in lead.evidence)
    return {
        "company": lead.company,
        "website": lead.website,
        "disposition": lead.disposition,
        "overall": lead.overall.value,
        "independent": _criterion(lead, "independent", "status"),
        "independent_reason": _criterion(lead, "independent", "reason"),
        "specialty": _criterion(lead, "specializes_mortgage_protection", "status"),
        "specialty_reason": _criterion(lead, "specializes_mortgage_protection", "reason"),
        "employees_criterion": _criterion(lead, "employees_5_to_100", "status"),
        "employees_reason": _criterion(lead, "employees_5_to_100", "reason"),
        "age_criterion": _criterion(lead, "owner_under_50", "status"),
        "age_reason": _criterion(lead, "owner_under_50", "reason"),
        "evidence": evidence,
        "owner_name": lead.owner_name.value or "",
        "owner_name_status": lead.owner_name.status.value,
        "owner_name_confidence": f"{lead.owner_name.confidence:.2f}",
        "owner_name_source": lead.owner_name.source,
        "owner_name_url": lead.owner_name.source_url or "",
        "owner_name_note": lead.owner_name.note,
        "email": lead.email.value or "",
        "email_status": lead.email.status.value,
        "email_confidence": f"{lead.email.confidence:.2f}",
        "email_source": lead.email.source,
        "email_url": lead.email.source_url or "",
        "email_note": lead.email.note,
        "email_candidates": "; ".join(lead.email_candidates),
        "company_email": lead.company_email.value or "",
        "phone": lead.phone.value or "",
        "phone_status": lead.phone.status.value,
        "phone_confidence": f"{lead.phone.confidence:.2f}",
        "phone_source": lead.phone.source,
        "phone_url": lead.phone.source_url or "",
        "phone_note": lead.phone.note,
        "age_estimate": lead.age.value or "",
        "age_status": lead.age.status.value,
        "age_confidence": f"{lead.age.confidence:.2f}",
        "age_source": lead.age.source,
        "age_url": lead.age.source_url or "",
        "age_note": lead.age.note,
        "employees": lead.employees.value or "",
        "employees_status": lead.employees.status.value,
        "employees_confidence": f"{lead.employees.confidence:.2f}",
        "employees_source": lead.employees.source,
        "employees_note": lead.employees.note,
        "freshness_site": lead.freshness.site_up,
        "freshness_mx": lead.freshness.mx,
        "freshness_person": lead.freshness.person_on_site,
        "freshness_license": lead.freshness.license,
        "npn": lead.npn or "",
        "license_issue_date": lead.license_issue_date or "",
        "gaps": "; ".join(lead.gaps),
        "next_actions": " | ".join(lead.next_actions),
        "pages_fetched": str(lead.pages_fetched),
        "error": lead.error or "",
    }


def write_csv(path: Path, leads: list[Lead]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LEAD_COLUMNS)
        writer.writeheader()
        for lead in leads:
            writer.writerow(lead_row(lead))


def write_xlsx(path: Path, leads: list[Lead], scoreboard: list[SourceTally]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    sheet = book.active
    sheet.title = "Leads"
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    fills = {
        "qualified": PatternFill("solid", fgColor="C6EFCE"),
        "disqualified": PatternFill("solid", fgColor="F8CBAD"),
        "needs_review": PatternFill("solid", fgColor="FFF2CC"),
    }
    sheet.append(LEAD_COLUMNS)
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for lead in leads:
        row = lead_row(lead)
        sheet.append([row[column] for column in LEAD_COLUMNS])
        fill = fills.get(lead.disposition)
        if fill:
            sheet.cell(sheet.max_row, 3).fill = fill
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = {"company": 28, "website": 36, "evidence": 60, "next_actions": 50, "age_note": 40}
    for index, name in enumerate(LEAD_COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = widths.get(name, 18)

    evidence = book.create_sheet("Evidence")
    evidence.append(["company", "website", "phrase", "quote", "url"])
    for cell in evidence[1]:
        cell.fill = header_fill
        cell.font = header_font
    for lead in leads:
        for item in lead.evidence:
            evidence.append([lead.company, lead.website, item.phrase, item.quote, item.url])
    evidence.freeze_panes = "A2"
    evidence.column_dimensions["A"].width = 28
    evidence.column_dimensions["D"].width = 80
    evidence.column_dimensions["E"].width = 40
    for row in evidence.iter_rows(min_row=2, max_col=5):
        row[3].alignment = Alignment(wrap_text=True)

    board = book.create_sheet("Scoreboard")
    board.append(["source", "calls", "hits", "hit_rate", "fields_filled", "partials", "errors", "cost_per_call", "cost_per_found_contact", "note"])
    for cell in board[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in scoreboard:
        rate = None if row.hit_rate is None else round(row.hit_rate, 3)
        note = row.display_note()
        board.append(
            [
                row.source,
                row.calls,
                row.hits,
                rate,
                row.fields,
                row.partials,
                row.errors,
                row.cost_per_call,
                None if row.cost_per_found_contact is None else round(row.cost_per_found_contact, 4),
                note,
            ]
        )
    board.freeze_panes = "A2"
    board.column_dimensions["A"].width = 22
    board.column_dimensions["J"].width = 60
    book.save(path)


def summarize(leads: list[Lead]) -> str:
    if not leads:
        return "No leads."
    counts = Counter(lead.disposition for lead in leads)
    lines = [
        f"{len(leads)} leads.",
        f"qualified (every required criterion PASS): {counts.get('qualified', 0)}",
        f"disqualified (at least one FAIL): {counts.get('disqualified', 0)}",
        f"needs_review (no FAIL, at least one UNKNOWN): {counts.get('needs_review', 0)}",
        "",
        "Field coverage. 'found' means we have a value with a source. Age found is still an estimate or a floor, not a birthday.",
    ]
    for label, attr in (
        ("owner name", "owner_name"),
        ("owner email", "email"),
        ("phone", "phone"),
        ("age estimate", "age"),
        ("employees", "employees"),
    ):
        found = sum(1 for lead in leads if not lead.field(attr).blank())
        lines.append(f"  {label}: {found}/{len(leads)}")
    lines.append("")
    lines.append("Why rows stayed UNKNOWN (these were kept):")
    reasons: Counter[str] = Counter()
    for lead in leads:
        for item in lead.criteria:
            if item.status == Tri.UNKNOWN:
                reasons[item.label] += 1
    if not reasons:
        lines.append("  None.")
    else:
        for label, count in reasons.most_common():
            lines.append(f"  {label}: {count}")
    failures = [lead for lead in leads if lead.disposition == "disqualified"]
    if failures:
        lines.append("")
        lines.append("Disqualified:")
        for lead in failures:
            failed = [item.label for item in lead.criteria if item.status == Tri.FAIL]
            lines.append(f"  {lead.company}: {', '.join(failed)}")
    return "\n".join(lines)


def load_input_csv(path: Path) -> list[Lead]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} has no header row")
        headers = {}
        for name in reader.fieldnames:
            if not name:
                continue
            key = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
            headers.setdefault(key, name)
        leads: list[Lead] = []
        for raw in reader:
            def cell(*aliases: str) -> str:
                for alias in aliases:
                    original = headers.get(alias)
                    if original is not None:
                        return (raw.get(original) or "").strip()
                return ""

            company = cell("company", "company_name", "business", "agency", "organization")
            website = cell("website", "url", "site", "web", "domain")
            if not company:
                company = cell("name")
            if not website:
                continue
            lead = Lead(company=company or website, website=website)
            _lock(lead, "owner_name", cell("owner_name", "owner", "founder", "ceo", "contact_name"))
            _lock(lead, "email", cell("email", "owner_email", "email_address"))
            _lock(lead, "phone", cell("phone", "owner_phone", "telephone", "mobile"))
            _lock(lead, "age", cell("age", "owner_age", "age_estimate"))
            _lock(lead, "employees", cell("employees", "employee_count", "headcount", "staff"))
            leads.append(lead)
    if not leads:
        raise ValueError(f"{path} has no rows with a website")
    return leads


def _lock(lead: Lead, name: str, value: str) -> None:
    if not value:
        return
    from super_jenius.sleuth.models import FieldStatus, FieldValue

    setattr(
        lead,
        name,
        FieldValue(value=value, status=FieldStatus.FOUND, confidence=1.0, source="input", note="Already in the input file. Not overwritten.", locked=True),
    )
