"""foreman: one model watches a coding agent until the checks actually pass."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console

from super_jenius import __version__
from super_jenius.doctor import foreman_report
from super_jenius.foreman.builders import StubBuilder, resolve_builder
from super_jenius.foreman.loop import run_loop
from super_jenius.foreman.spec import draft_from_idea, load_spec, parse_spec
from super_jenius.foreman.supervisor import LLMSupervisor, StubSupervisor
from super_jenius.llm import LLMError
from super_jenius.keysfile import open_keys_file
from super_jenius.paths import package_data
from super_jenius.settings import load_settings

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Supervise a coding agent until the checks pass.")
console = Console()


@app.callback()
def main_callback() -> None:
    """One LLM supervises a coding agent. The checks, not the model, decide when it's done."""


@app.command()
def doctor() -> None:
    """Show the supervisor, which coding CLIs are installed, and what to add."""
    console.print(foreman_report())


@app.command()
def keys(
    no_edit: bool = typer.Option(False, "--no-edit", help="Create the keys file if needed and print the path. Do not open an editor."),
) -> None:
    """Same as sleuth keys: open ~/super-jenius-keys.env."""
    path, _opened = open_keys_file(edit=not no_edit)
    console.print(str(path), soft_wrap=True, highlight=False)


@app.command()
def demo(
    out: Path = typer.Option(Path("foreman-demo"), help="Project directory the stub builder writes into."),
) -> None:
    """Run the supervise loop on a tiny spec, with the stub supervisor and builder. No keys."""
    spec = parse_spec(package_data("foreman_demo_spec.md").read_text(encoding="utf-8"), "tip calculator")
    console.print("[bold]foreman demo[/bold]  stub supervisor, stub builder, real checks, real git commits.")
    result = run_loop(
        spec,
        out,
        StubSupervisor(),
        StubBuilder(),
        max_iterations=6,
        stuck_after=2,
        max_strategy_changes=2,
        webhook=load_settings().foreman_webhook_url,
        builder_timeout=30,
        check_timeout=30,
    )
    _print_result(result)


@app.command()
def run(
    spec_path: Path = typer.Argument(..., help="Markdown spec with a goal, acceptance criteria, and check commands."),
    out: Path | None = typer.Option(None, help="Project directory. Defaults to ./builds/<spec name>."),
    builder: str | None = typer.Option(None, help="claude, codex, cursor, aider, or stub."),
    max_iterations: int | None = typer.Option(None),
    stuck_after: int | None = typer.Option(None),
) -> None:
    """Supervise a real coding CLI, or the stub if you pass --builder stub."""
    settings = load_settings()
    spec = load_spec(spec_path)
    workdir = out or Path("builds") / _slug(spec.title)
    chosen = resolve_builder(builder or settings.foreman_builder)
    supervisor = _supervisor(settings, allow_stub=isinstance(chosen, StubBuilder))
    console.print(f"[bold]foreman run[/bold]  {spec.title}")
    console.print(f"builder: {chosen.name}    supervisor: {getattr(supervisor, 'name', 'llm')}")
    result = run_loop(
        spec,
        workdir,
        supervisor,
        chosen,
        max_iterations=max_iterations or settings.foreman_max_iterations,
        stuck_after=stuck_after or settings.foreman_stuck_after,
        webhook=settings.foreman_webhook_url,
        usd_per_call=settings.foreman_usd_per_supervisor_call,
        max_usd=settings.foreman_max_usd,
    )
    _print_result(result)
    if result.status != "done":
        raise typer.Exit(code=1)


@app.command()
def idea(
    text: str = typer.Argument(..., help="One sentence. A keyed supervisor turns it into a spec."),
    out: Path = typer.Option(Path("spec.md"), help="Where to write the spec."),
) -> None:
    """Expand a one-line idea into a spec. Without an LLM key, write a draft you finish."""
    settings = load_settings()
    if settings.llm_ready() is None:
        out.write_text(draft_from_idea(text), encoding="utf-8")
        console.print(f"No LLM key, so I wrote a draft spec at {out}.")
        console.print("Fill in the checks, then run: foreman run " + str(out))
        console.print("Or add XAI_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY and run idea again.")
        return
    from super_jenius.llm import LLM, parse_json_block

    async def _expand() -> str:
        client = LLM(settings)
        raw = await client.complete(
            "You write a build spec for a coding agent. Reply with JSON: "
            '{"title": "...", "markdown": "..."} . The markdown must include a Goal, '
            "Acceptance criteria as bullets, and a Checks section whose bullets are shell commands.",
            text,
            max_tokens=1200,
        )
        data = parse_json_block(raw)
        title = str(data.get("title") or text[:60])
        markdown = str(data.get("markdown") or "")
        if not markdown.startswith("---"):
            markdown = f"---\ntitle: {title}\n---\n\n{markdown}"
        return markdown

    try:
        out.write_text(asyncio.run(_expand()), encoding="utf-8")
    except LLMError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"Wrote {out}. Run it with: foreman run {out}")


@app.command()
def batch(
    source: Path = typer.Argument(..., help="A folder of .md specs, or a text file with one idea per line."),
    out: Path = typer.Option(Path("builds"), help="Parent directory. Each spec gets its own folder."),
    builder: str | None = typer.Option(None),
) -> None:
    """Run a folder of specs, or a list of one-line ideas. One project directory each."""
    settings = load_settings()
    jobs = _batch_jobs(source)
    if not jobs:
        console.print("Nothing to run.")
        raise typer.Exit(code=2)
    chosen_name = builder or settings.foreman_builder
    failures = 0
    for index, (name, spec) in enumerate(jobs, start=1):
        workdir = out / _slug(name)
        console.print(f"\n[bold]({index}/{len(jobs)}) {name}[/bold]")
        chosen = resolve_builder(chosen_name)
        supervisor = _supervisor(settings, allow_stub=isinstance(chosen, StubBuilder))
        result = run_loop(
            spec,
            workdir,
            supervisor,
            chosen,
            max_iterations=settings.foreman_max_iterations,
            stuck_after=settings.foreman_stuck_after,
            webhook=settings.foreman_webhook_url,
            usd_per_call=settings.foreman_usd_per_supervisor_call,
            max_usd=settings.foreman_max_usd,
        )
        _print_result(result)
        if result.status != "done":
            failures += 1
    console.print(f"\n{len(jobs) - failures} done, {failures} not done.")
    if failures:
        raise typer.Exit(code=1)


def _batch_jobs(source: Path):
    from super_jenius.foreman.spec import parse_spec

    jobs = []
    if source.is_dir():
        for path in sorted(source.glob("*.md")):
            jobs.append((path.stem, load_spec(path)))
        return jobs
    for line in source.read_text(encoding="utf-8").splitlines():
        idea_text = line.strip()
        if not idea_text or idea_text.startswith("#"):
            continue
        drafted = draft_from_idea(idea_text)
        jobs.append((idea_text[:40], parse_spec(drafted, idea_text[:40])))
    return jobs


def _supervisor(settings, allow_stub: bool):
    if settings.llm_ready() is None:
        if allow_stub:
            return StubSupervisor()
        console.print("No LLM key. Set XAI_API_KEY, ANTHROPIC_API_KEY, or OPENAI_API_KEY.")
        console.print("Or run `foreman demo` to see the loop with the stub supervisor.")
        raise typer.Exit(code=2)
    return LLMSupervisor(settings)


def _print_result(result) -> None:
    console.print(f"status: [bold]{result.status}[/bold]  iterations: {result.iterations}")
    console.print(result.summary)
    for turn in result.turns:
        mark = "green" if turn.checks_ok else "red"
        console.print(f"  {turn.iteration}. [{mark}] {turn.decision}: {turn.reason}")
    console.print(f"transcript: {result.workdir}/.foreman/transcript.jsonl")


def _slug(text: str) -> str:
    cleaned = "".join(char.lower() if char.isalnum() else "-" for char in text)
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-")[:48] or "project"


def main() -> None:
    app()


if __name__ == "__main__":
    main()
