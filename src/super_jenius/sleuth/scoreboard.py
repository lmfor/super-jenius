"""Which source actually filled a field, and what it cost when you priced the call."""

from __future__ import annotations

from dataclasses import dataclass, field

from super_jenius.sleuth.models import Lead, SourceEvent


@dataclass
class SourceTally:
    source: str
    calls: int = 0
    hits: int = 0
    fields: int = 0
    partials: int = 0
    errors: int = 0
    skipped: int = 0
    skip_reason: str = ""
    cost_per_call: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def hit_rate(self) -> float | None:
        if self.calls <= 0:
            return None
        return self.hits / self.calls

    @property
    def spend(self) -> float | None:
        if self.cost_per_call is None:
            return None
        return self.calls * self.cost_per_call

    @property
    def cost_per_found_contact(self) -> float | None:
        if self.spend is None or self.hits <= 0:
            return None
        return self.spend / self.hits

    def display_note(self) -> str:
        """A skip on one row should not erase the hits on the others."""
        if self.calls == 0:
            return self.skip_reason
        bits = list(self.notes)
        if self.skipped:
            bits.append(f"{self.skipped} skipped")
        return "; ".join(bits)


def tally(
    leads: list[Lead],
    costs: dict[str, float],
    skipped: dict[str, str] | None = None,
    extra: list[SourceEvent] | None = None,
) -> list[SourceTally]:
    board: dict[str, SourceTally] = {}
    events: list[SourceEvent] = [event for lead in leads for event in lead.events]
    events.extend(extra or [])
    for event in events:
            row = board.setdefault(event.source, SourceTally(source=event.source))
            row.calls += event.calls
            row.hits += event.hits
            row.fields += event.fields
            row.partials += event.partials
            if event.error:
                row.errors += 1
                if event.error not in row.notes:
                    row.notes.append(event.error)
            if event.skipped:
                row.skipped += 1
                row.skip_reason = event.skipped
    for source, reason in (skipped or {}).items():
        row = board.setdefault(source, SourceTally(source=source))
        if row.calls == 0 and not row.skip_reason:
            row.skip_reason = reason
    for source, row in board.items():
        if source in costs:
            row.cost_per_call = costs[source]
    order = [
        "website",
        "texas_license",
        "duckduckgo",
        "serper",
        "brave",
        "serpapi",
        "google_cse",
        "search",
        "email_patterns",
        "hunter",
        "enrichso",
        "fullenrich",
        "apollo",
        "pdl",
        "google_places",
        "opencorporates",
        "millionverifier",
        "zerobounce",
        "neverbounce",
        "reoon",
        "llm",
        "naic_sbs",
        "nipr",
    ]
    rank = {name: index for index, name in enumerate(order)}
    return sorted(board.values(), key=lambda row: (rank.get(row.source, 50), row.source))


def _clip(text: str, width: int) -> str:
    text = " ".join(text.split())
    if len(text) <= width:
        return text
    if width <= 1:
        return "…"
    cut = text[: width - 1].rsplit(" ", 1)[0]
    if not cut:
        cut = text[: width - 1]
    return cut + "…"


def render_terminal_scoreboard(rows: list[SourceTally], *, width: int = 100) -> str:
    """A scoreboard that fits a normal terminal.

    Zero-call rows (locked vendors, manual-only sources) are left out. The
    full table, notes included, is written to SUMMARY.md.
    """
    width = max(72, min(width, 100))
    shown = [row for row in rows if row.calls or row.hits or row.errors]
    source_w = 16
    prefix = f"{'source':<{source_w}}  {'calls':>5}  {'hits':>4}  {'rate':>5}  {'fields':>6}  "
    note_w = max(12, width - len(prefix))
    lines = [prefix + "note"]
    for row in shown:
        rate = "—" if row.hit_rate is None else f"{row.hit_rate:.0%}"
        note = _clip(row.display_note(), note_w)
        source = row.source if len(row.source) <= source_w else row.source[: source_w - 1] + "…"
        lines.append(f"{source:<{source_w}}  {row.calls:>5}  {row.hits:>4}  {rate:>5}  {row.fields:>6}  {note}")
    hidden = len(rows) - len(shown)
    lines.append("")
    if hidden:
        lines.append(f"{hidden} sources with no calls are hidden (no key, or manual-only).")
    lines.append("Full scoreboard, including those sources, is in SUMMARY.md.")
    return "\n".join(lines)


def format_scoreboard(rows: list[SourceTally]) -> str:
    headers = (
        "source",
        "calls",
        "hits",
        "hit rate",
        "fields",
        "partials",
        "errors",
        "cost/found",
        "note",
    )
    table = ["  ".join(headers)]
    for row in rows:
        rate = "—" if row.hit_rate is None else f"{row.hit_rate:.0%}"
        if row.cost_per_found_contact is None:
            cost = "—" if row.cost_per_call is None else "n/a"
        else:
            cost = f"${row.cost_per_found_contact:.3f}"
        note = row.display_note()
        table.append(
            "  ".join(
                [
                    row.source,
                    str(row.calls),
                    str(row.hits),
                    rate,
                    str(row.fields),
                    str(row.partials),
                    str(row.errors),
                    cost,
                    note,
                ]
            )
        )
    return "\n".join(table)


def empty_event(source: str, skipped: str | None = None, error: str | None = None) -> SourceEvent:
    return SourceEvent(source=source, calls=0 if skipped else 1, skipped=skipped, error=error)
