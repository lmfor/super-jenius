"""sleuth: fill the holes in a lead list, and say when you still don't know."""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import typer
from rich.console import Console

from super_jenius import __version__
from super_jenius.cache import DiskCache, default_cache_path
from super_jenius.doctor import sleuth_report
from super_jenius.net import Http
from super_jenius.keysfile import open_keys_file
from super_jenius.paths import default_criteria_path, package_data
from super_jenius.searchfile import open_search_file
from super_jenius.settings import load_settings
from super_jenius.sleuth.criteria import load_criteria
from super_jenius.sleuth.export import load_input_csv, summarize, write_csv, write_xlsx
from super_jenius.sleuth.models import Lead
from super_jenius.sleuth.pipeline import discover_leads, research_many, skipped_sources
from super_jenius.sleuth.scoreboard import format_scoreboard, render_terminal_scoreboard, tally
from super_jenius.sleuth.search import NO_SEARCH_KEY_MESSAGE, hunt_needs_search_key

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Find the contact your cascade missed, and keep the unknowns.")
console = Console()


def _version() -> None:
    console.print(__version__)


@app.callback()
def main_callback() -> None:
    """Gap-driven lead qualification and contact finding."""


@app.command()
def doctor() -> None:
    """Show which sources are on, and which keys are filled in. Values are not printed."""
    console.print(sleuth_report())


@app.command()
def keys(
    no_edit: bool = typer.Option(False, "--no-edit", help="Create the keys file if needed and print the path. Do not open an editor."),
) -> None:
    """Create ~/super-jenius-keys.env if it is missing, print the path, and open it."""
    path, _opened = open_keys_file(edit=not no_edit)
    console.print(str(path), soft_wrap=True, highlight=False)


@app.command()
def search(
    no_edit: bool = typer.Option(False, "--no-edit", help="Create the requirements file if needed and print the path. Do not open an editor."),
) -> None:
    """Create ~/super-jenius-search.yaml if it is missing, print the path, and open it."""
    path, _opened = open_search_file(edit=not no_edit)
    console.print(str(path), soft_wrap=True, highlight=False)


@app.command("env-example")
def env_example() -> None:
    """Print a .env template. Redirect it: sleuth env-example > .env"""
    text = package_data("env.example").read_text(encoding="utf-8")
    import sys

    sys.stdout.write(text if text.endswith("\n") else text + "\n")


@app.command()
def demo(
    out: Path = typer.Option(Path("sleuth-demo"), help="Where to write the spreadsheet."),
    limit: int = typer.Option(0, help="Stop after this many agencies. 0 means the whole built-in list."),
    max_pages: int = typer.Option(5, help="Pages to read on each site."),
    concurrency: int = typer.Option(4, help="How many agencies to work at once."),
    delay: float = typer.Option(0.75, help="Seconds between requests to the same host."),
    fresh: bool = typer.Option(False, help="Ignore a previous checkpoint in the output folder."),
) -> None:
    """Run the mortgage-protection pipeline on the built-in list. No key, no input file."""
    raw = json.loads(package_data("demo_agencies.json").read_text(encoding="utf-8"))
    leads = [Lead(company=item["company"], website=item["website"]) for item in raw]
    if limit > 0:
        leads = leads[:limit]
    criteria = _criteria(None)
    console.print(f"[bold]sleuth demo[/bold]  {len(leads)} agencies, no API keys, criteria: {criteria.name}")
    _run(leads, criteria, out, max_pages=max_pages, concurrency=concurrency, delay=delay, fresh=fresh, search_gaps=True, discover=False)


@app.command()
def hunt(
    out: Path = typer.Option(Path("sleuth-hunt"), help="Where to write the spreadsheet."),
    limit: int = typer.Option(15, help="How many new domains to keep from search."),
    criteria_path: Path | None = typer.Option(None, "--criteria", help="YAML criteria file. Defaults to config/mortgage-protection.yaml or the built-in one."),
    max_pages: int = typer.Option(4),
    concurrency: int = typer.Option(4),
    delay: float = typer.Option(0.75),
    fresh: bool = typer.Option(False),
) -> None:
    """Discover agencies from search, then qualify and enrich them."""
    criteria = _criteria(criteria_path)
    settings = load_settings()
    cache = DiskCache(default_cache_path())
    http = Http(cache, delay=delay, concurrency=concurrency)

    async def _discover():
        try:
            return await discover_leads(http, settings, criteria, limit)
        finally:
            await http.close()

    console.print(f"[bold]sleuth hunt[/bold]  looking for up to {limit} sites")
    leads, extra = asyncio.run(_discover())
    cache.close()
    if not leads:
        if hunt_needs_search_key(settings, leads):
            console.print(NO_SEARCH_KEY_MESSAGE, soft_wrap=True, highlight=False)
        else:
            detail = "; ".join(event.error for event in extra if event.error) or "Search returned no agency sites."
            console.print(detail, soft_wrap=True, highlight=False)
        raise typer.Exit(code=1)
    console.print(f"Found {len(leads)} domains. Reading them.")
    cache2 = DiskCache(default_cache_path())
    http2 = Http(cache2, delay=delay, concurrency=concurrency)
    try:
        _run_with(http2, leads, criteria, out, max_pages=max_pages, concurrency=concurrency, fresh=fresh, search_gaps=False, extra_events=extra)
    finally:
        cache2.close()


@app.command()
def enrich(
    csv_path: Path | None = typer.Argument(None, help="Your existing lead CSV. Fills blank cells only."),
    demo_csv: bool = typer.Option(False, "--demo-csv", help="Use the built-in sample CSV."),
    out: Path = typer.Option(Path("sleuth-enrich"), help="Where to write the filled spreadsheet."),
    criteria_path: Path | None = typer.Option(None, "--criteria"),
    max_pages: int = typer.Option(4),
    concurrency: int = typer.Option(4),
    delay: float = typer.Option(0.75),
    fresh: bool = typer.Option(False),
) -> None:
    """Fill only the missing fields in a CSV you already have."""
    if demo_csv:
        source = package_data("partial-leads.csv")
        source_label = "the built-in sample CSV"
    elif csv_path is None:
        console.print("Pass a CSV path, or run [bold]sleuth enrich --demo-csv[/bold].")
        raise typer.Exit(code=2)
    else:
        source = csv_path
        source_label = source.name
    leads = load_input_csv(source)
    criteria = _criteria(criteria_path)
    console.print(f"[bold]sleuth enrich[/bold]  {len(leads)} rows from {source_label}. Filled cells stay filled.")
    _run(leads, criteria, out, max_pages=max_pages, concurrency=concurrency, delay=delay, fresh=fresh, search_gaps=True, discover=False)


def _run(leads, criteria, out: Path, *, max_pages, concurrency, delay, fresh, search_gaps, discover) -> None:
    cache = DiskCache(default_cache_path())
    http = Http(cache, delay=delay, concurrency=concurrency)
    try:
        _run_with(http, leads, criteria, out, max_pages=max_pages, concurrency=concurrency, fresh=fresh, search_gaps=search_gaps, extra_events=None)
    finally:
        cache.close()


def _run_with(http, leads, criteria, out: Path, *, max_pages, concurrency, fresh, search_gaps, extra_events) -> None:
    out.mkdir(parents=True, exist_ok=True)
    checkpoint = out / "checkpoint.jsonl"
    done: dict[str, Lead] = {}
    if fresh and checkpoint.exists():
        checkpoint.unlink()
    if checkpoint.exists() and not fresh:
        for line in checkpoint.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            lead = Lead.model_validate_json(line)
            done[_key(lead.website)] = lead
        if done:
            console.print(f"Resuming. {len(done)} already in {checkpoint}.")
    pending = [lead for lead in leads if _key(lead.website) not in done]
    settings = load_settings()
    lock = threading.Lock()

    def on_done(lead: Lead) -> None:
        with lock:
            with checkpoint.open("a", encoding="utf-8") as handle:
                handle.write(lead.model_dump_json() + "\n")
        bits = []
        for label, attr in (("owner", "owner_name"), ("email", "email"), ("phone", "phone"), ("age", "age")):
            value = lead.field(attr)
            bits.append(f"{label}={'—' if value.blank() else value.value}")
        console.print(f"  {lead.disposition:13}  {lead.company[:32]:32}  " + "  ".join(bits))

    if pending:
        async def _research():
            try:
                return await research_many(
                    pending,
                    criteria,
                    http,
                    settings,
                    max_pages=max_pages,
                    search_gaps=search_gaps,
                    concurrency=concurrency,
                    on_done=on_done,
                )
            finally:
                await http.close()

        finished = asyncio.run(_research())
        for lead in finished:
            done[_key(lead.website)] = lead
    else:
        asyncio.run(http.close())
    ordered = []
    for lead in leads:
        ordered.append(done.get(_key(lead.website), lead))
    extra = list(extra_events or [])
    board = tally(ordered, settings.costs, skipped_sources(settings), extra)
    csv_path = out / "leads.csv"
    xlsx_path = out / "leads.xlsx"
    write_csv(csv_path, ordered)
    write_xlsx(xlsx_path, ordered, board)
    summary = summarize(ordered)
    (out / "SUMMARY.md").write_text(summary + "\n\n## Scoreboard\n\n```\n" + format_scoreboard(board) + "\n```\n", encoding="utf-8")
    console.print()
    console.print(summary)
    console.print()
    width = console.width or 100
    console.print(render_terminal_scoreboard(board, width=width), highlight=False, soft_wrap=True)
    console.print(f"\nWrote {csv_path.resolve()}", soft_wrap=True, highlight=False)
    console.print(f"Wrote {xlsx_path.resolve()}", soft_wrap=True, highlight=False)


def _criteria(explicit: Path | None):
    path = explicit or default_criteria_path()
    try:
        return load_criteria(path)
    except (ValueError, OSError) as exc:
        console.print(str(exc))
        raise typer.Exit(code=1) from None


def _key(website: str) -> str:
    return website.lower().rstrip("/")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
