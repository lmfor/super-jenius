"""Tell Frank exactly which keys are set and which line to add."""

from __future__ import annotations

import shutil
import sys

from super_jenius import __version__
from super_jenius.keysfile import keys_file_path
from super_jenius.paths import default_criteria_path
from super_jenius.settings import Settings, load_settings
from super_jenius.sleuth.criteria import load_criteria, requirements_summary

SLEUTH_KEYS = [
    ("XAI_API_KEY", "LLM", "Grok via xAI. Also set SJ_LLM_PROVIDER=xai if you have more than one key."),
    ("ANTHROPIC_API_KEY", "LLM", "Claude. Set SJ_LLM_PROVIDER=anthropic to prefer it."),
    ("OPENAI_API_KEY", "LLM", "GPT. Set SJ_LLM_PROVIDER=openai to prefer it."),
    ("SERPER_API_KEY", "search", "Serper Google search. Replaces DuckDuckGo."),
    ("BRAVE_API_KEY", "search", "Brave search API."),
    ("SERPAPI_API_KEY", "search", "SerpAPI."),
    ("GOOGLE_CSE_KEY", "search", "Google Custom Search, also needs GOOGLE_CSE_CX."),
    ("GOOGLE_CSE_CX", "search", "The Custom Search engine id that goes with GOOGLE_CSE_KEY."),
    ("HUNTER_API_KEY", "email", "Hunter.io email finder."),
    ("ENRICHSO_API_KEY", "email", "Enrich.so email finder."),
    ("FULLENRICH_API_KEY", "email", "FullEnrich. Also returns phones."),
    ("APOLLO_API_KEY", "email", "Apollo people match. Also a headcount estimate."),
    ("PDL_API_KEY", "email", "People Data Labs. Email, phone, birth year, headcount."),
    ("MILLIONVERIFIER_API_KEY", "verify", "Turns a guessed email pattern into valid or invalid."),
    ("ZEROBOUNCE_API_KEY", "verify", "Email verifier."),
    ("NEVERBOUNCE_API_KEY", "verify", "Email verifier."),
    ("REOON_API_KEY", "verify", "Email verifier."),
    ("GOOGLE_PLACES_API_KEY", "phone", "Business phone from Google Places, only when the website matches."),
    ("OPENCORPORATES_API_TOKEN", "officer", "Company officers. Needs a paid or open-data token."),
]

BUILDERS = [
    ("claude", "Claude Code", "npm install -g @anthropic-ai/claude-code"),
    ("codex", "OpenAI Codex CLI", "npm install -g @openai/codex"),
    ("agent", "Cursor CLI (agent)", "curl https://cursor.com/install -fsS | bash"),
    ("cursor-agent", "Cursor CLI (cursor-agent)", "curl https://cursor.com/install -fsS | bash"),
    ("aider", "Aider", "pipx install aider-chat"),
]


def _line(ok: bool, label: str, detail: str) -> str:
    mark = "READY " if ok else "LOCKED"
    return f"  {mark}  {label}: {detail}"


def _requirements_lines() -> list[str]:
    path = default_criteria_path()
    try:
        criteria = load_criteria(path)
    except (ValueError, OSError) as exc:
        return [f"Requirements: {path}", str(exc)]
    return [f"Requirements: {path}", requirements_summary(criteria)]


def sleuth_report(settings: Settings | None = None) -> str:
    settings = settings or load_settings()
    lines = [
        f"sleuth doctor  (super-jenius {__version__})",
        f"Python {sys.version.split()[0]}  (need 3.11+)",
        f"uv: {shutil.which('uv') or 'not on PATH. The bootstrap installs it.'}",
        *_requirements_lines(),
        "",
        "Zero-key sources, always available:",
        _line(True, "website", "crawl about/team/contact, JSON-LD, mailto, tel. Honors robots.txt."),
        _line(True, "qualification", "PASS / FAIL / UNKNOWN for the criteria file. Unknowns are kept."),
        _line(True, "email patterns + MX", "guesses stay candidates until a verifier or the site confirms them."),
        _line(True, "texas license", "Texas Department of Insurance open data. Other states are not scraped."),
        _line(True, "duckduckgo", "html search for discovery and for a missing name or age. Best effort."),
        "",
        "Not automated, on purpose:",
        _line(False, "NAIC SBS", "https://sbs.naic.org/solar-external-lookup/  Their terms forbid scripted downloads."),
        _line(False, "NIPR", "Producer Database is a paid subscriber product. There is no public API to turn on."),
        "",
        "Keys:",
        f"Keys file: {keys_file_path()}",
        "sleuth keys opens it. A .env in this folder overrides it. Values are not shown.",
    ]
    ready = settings.llm_ready()
    if ready:
        lines.append(_line(True, "LLM", f"{ready[0]} / {ready[1]}"))
    else:
        lines.append(_line(False, "LLM", "no key. Heuristics still run. Add ONE key in the keys file."))
    set_names = []
    missing_names = []
    for env_name, _group, detail in SLEUTH_KEYS:
        present = _present(settings, env_name)
        if present:
            set_names.append(env_name)
            lines.append(_line(True, env_name, "set. " + detail))
        else:
            missing_names.append(env_name)
            lines.append(_line(False, env_name, "not set. " + detail))
            lines.append(f"           add:  {env_name}=")
    lines.append("")
    lines.append("Set: " + (", ".join(set_names) if set_names else "(none)"))
    lines.append("Not set: " + (", ".join(missing_names) if missing_names else "(none)"))
    lines.append("")
    lines.append("Cost per found contact appears on the scoreboard only for sources you price.")
    lines.append("Example:  SLEUTH_COST_HUNTER=0.03")
    lines.append("Put your real price. A blank stays blank. Sleuth will not invent one.")
    lines.append("")
    lines.append("Open the keys file with:  sleuth keys")
    return "\n".join(lines)


def _present(settings: Settings, env_name: str) -> bool:
    mapping = {
        "XAI_API_KEY": settings.xai_api_key,
        "ANTHROPIC_API_KEY": settings.anthropic_api_key,
        "OPENAI_API_KEY": settings.openai_api_key,
        "SERPER_API_KEY": settings.serper_api_key,
        "BRAVE_API_KEY": settings.brave_api_key,
        "SERPAPI_API_KEY": settings.serpapi_api_key,
        "GOOGLE_CSE_KEY": settings.google_cse_key,
        "GOOGLE_CSE_CX": settings.google_cse_cx,
        "HUNTER_API_KEY": settings.hunter_api_key,
        "ENRICHSO_API_KEY": settings.enrichso_api_key,
        "FULLENRICH_API_KEY": settings.fullenrich_api_key,
        "APOLLO_API_KEY": settings.apollo_api_key,
        "PDL_API_KEY": settings.pdl_api_key,
        "MILLIONVERIFIER_API_KEY": settings.millionverifier_api_key,
        "ZEROBOUNCE_API_KEY": settings.zerobounce_api_key,
        "NEVERBOUNCE_API_KEY": settings.neverbounce_api_key,
        "REOON_API_KEY": settings.reoon_api_key,
        "GOOGLE_PLACES_API_KEY": settings.google_places_api_key,
        "OPENCORPORATES_API_TOKEN": settings.opencorporates_api_token,
    }
    return bool(mapping.get(env_name))


def _attr(env_name: str) -> str:
    return env_name.lower()


def foreman_report(settings: Settings | None = None) -> str:
    settings = settings or load_settings()
    lines = [
        f"foreman doctor  (super-jenius {__version__})",
        f"Python {sys.version.split()[0]}",
        f"git: {shutil.which('git') or 'missing. Foreman checkpoints need git.'}",
        "",
        "Supervisor (the model that decides done vs try again):",
        f"Keys file: {keys_file_path()}",
    ]
    ready = settings.llm_ready()
    if ready:
        lines.append(_line(True, "LLM", f"{ready[0]} / {ready[1]}"))
    else:
        lines.append(_line(False, "LLM", "no key. `foreman demo` still runs, because it uses the stub supervisor."))
        lines.append("           add to the keys file:  XAI_API_KEY=    or ANTHROPIC_API_KEY=  or OPENAI_API_KEY=")
        lines.append("           and, if you set more than one:  SJ_LLM_PROVIDER=xai")
    lines.append("")
    lines.append("Builders (the coding agent that edits the project):")
    lines.append(_line(True, "stub", "built in. `foreman demo` uses this. No key, no install."))
    found_any = False
    for binary, label, install in BUILDERS:
        path = shutil.which(binary)
        if binary == "cursor-agent" and shutil.which("agent"):
            continue
        if path:
            found_any = True
            lines.append(_line(True, label, path))
        else:
            lines.append(_line(False, label, "not on PATH"))
            lines.append(f"           install:  {install}")
    if not found_any:
        lines.append("No real coding CLI is installed. Demo still works. A real build needs one of the installs above.")
    lines.append("")
    lines.append("Replit Agent has no API key you can drop in .env.")
    lines.append("The supported programmatic path is their MCP server (OAuth in a browser):")
    lines.append("  https://mcp.replit.com/server/mcp")
    lines.append("Foreman does not drive that. When a build is green, import the project folder into Replit to host it.")
    lines.append("")
    webhook = settings.foreman_webhook_url
    lines.append(
        _line(True, "webhook", webhook)
        if webhook
        else _line(False, "webhook", "optional. Add FOREMAN_WEBHOOK_URL= to ping Slack, ntfy, or Telegram when a build finishes.")
    )
    lines.append(f"Builder preference: {settings.foreman_builder or 'auto (first installed CLI, else stub)'}")
    lines.append(f"Max iterations: {settings.foreman_max_iterations}    stuck-after: {settings.foreman_stuck_after}")
    if settings.foreman_max_usd is not None:
        lines.append(f"Spend cap: ${settings.foreman_max_usd}")
    else:
        lines.append("Spend cap: off. Set FOREMAN_MAX_USD and FOREMAN_USD_PER_SUPERVISOR_CALL to turn it on.")
    return "\n".join(lines)
