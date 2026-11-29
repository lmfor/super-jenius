"""Environment, the home keys file, and an optional ./.env.

Missing keys mean the source is skipped, not that we crash.

Load order, lowest priority first:
1. ~/super-jenius-keys.env
2. ./.env in the current directory (overrides the home file)
3. Variables already exported in the shell (override both files)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from super_jenius.keysfile import keys_file_path


def _filled(values: dict[str, str | None]) -> dict[str, str]:
    found: dict[str, str] = {}
    for key, value in values.items():
        if not key or value is None:
            continue
        text = value.strip()
        if text:
            found[key] = text
    return found


def load_key_files() -> None:
    """Apply the home keys file, then let ./.env override it.

    A variable that is already in the environment is left alone. That is how a
    shell export beats both files, and how a second call does not clobber a
    value the process set itself.
    """
    home = keys_file_path()
    merged = _filled(dotenv_values(home)) if home.is_file() else {}
    local = Path.cwd() / ".env"
    if local.is_file():
        merged.update(_filled(dotenv_values(local)))
    for key, value in merged.items():
        if key in os.environ and os.environ.get(key, "").strip():
            continue
        os.environ[key] = value


def _get(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _float(name: str) -> float | None:
    raw = _get(name)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


@dataclass(frozen=True)
class Settings:
    xai_api_key: str | None
    anthropic_api_key: str | None
    openai_api_key: str | None
    llm_provider: str | None
    llm_model: str | None

    serper_api_key: str | None
    brave_api_key: str | None
    serpapi_api_key: str | None
    google_cse_key: str | None
    google_cse_cx: str | None

    hunter_api_key: str | None
    enrichso_api_key: str | None
    fullenrich_api_key: str | None
    apollo_api_key: str | None
    pdl_api_key: str | None

    millionverifier_api_key: str | None
    zerobounce_api_key: str | None
    neverbounce_api_key: str | None
    reoon_api_key: str | None

    google_places_api_key: str | None
    opencorporates_api_token: str | None

    costs: dict[str, float]

    foreman_builder: str | None
    foreman_webhook_url: str | None
    foreman_max_iterations: int
    foreman_stuck_after: int
    foreman_max_usd: float | None
    foreman_usd_per_supervisor_call: float | None

    def llm_ready(self) -> tuple[str, str, str] | None:
        """Return (provider, model, key) or None when no LLM is configured."""
        provider = (self.llm_provider or "").lower()
        available = {
            "xai": self.xai_api_key,
            "anthropic": self.anthropic_api_key,
            "openai": self.openai_api_key,
        }
        if provider in available and available[provider]:
            return provider, self._model_for(provider), available[provider]  # type: ignore[return-value]
        if provider and provider not in available:
            return None
        for name in ("xai", "anthropic", "openai"):
            if available[name]:
                return name, self._model_for(name), available[name]  # type: ignore[return-value]
        return None

    def _model_for(self, provider: str) -> str:
        if self.llm_model:
            return self.llm_model
        return {
            "xai": "grok-4-fast",
            "anthropic": "claude-sonnet-4-5",
            "openai": "gpt-4.1-mini",
        }[provider]

    def search_backend(self) -> str:
        if self.serper_api_key:
            return "serper"
        if self.brave_api_key:
            return "brave"
        if self.serpapi_api_key:
            return "serpapi"
        if self.google_cse_key and self.google_cse_cx:
            return "google_cse"
        return "duckduckgo"

    def cost(self, source: str) -> float | None:
        return self.costs.get(source)


def load_settings() -> Settings:
    load_key_files()
    costs: dict[str, float] = {}
    mapping = {
        "HUNTER": "hunter",
        "ENRICHSO": "enrichso",
        "FULLENRICH": "fullenrich",
        "APOLLO": "apollo",
        "PDL": "pdl",
        "MILLIONVERIFIER": "millionverifier",
        "ZEROBOUNCE": "zerobounce",
        "NEVERBOUNCE": "neverbounce",
        "REOON": "reoon",
        "GOOGLE_PLACES": "google_places",
        "SERPER": "serper",
        "BRAVE": "brave",
        "SERPAPI": "serpapi",
        "GOOGLE_CSE": "google_cse",
        "OPENCORPORATES": "opencorporates",
        "DUCKDUCKGO": "duckduckgo",
    }
    for env_name, source in mapping.items():
        value = _float(f"SLEUTH_COST_{env_name}")
        if value is not None:
            costs[source] = value
    iterations = _get("FOREMAN_MAX_ITERATIONS")
    stuck = _get("FOREMAN_STUCK_AFTER")
    return Settings(
        xai_api_key=_get("XAI_API_KEY"),
        anthropic_api_key=_get("ANTHROPIC_API_KEY"),
        openai_api_key=_get("OPENAI_API_KEY"),
        llm_provider=_get("SJ_LLM_PROVIDER"),
        llm_model=_get("SJ_LLM_MODEL"),
        serper_api_key=_get("SERPER_API_KEY"),
        brave_api_key=_get("BRAVE_API_KEY"),
        serpapi_api_key=_get("SERPAPI_API_KEY"),
        google_cse_key=_get("GOOGLE_CSE_KEY"),
        google_cse_cx=_get("GOOGLE_CSE_CX"),
        hunter_api_key=_get("HUNTER_API_KEY"),
        enrichso_api_key=_get("ENRICHSO_API_KEY"),
        fullenrich_api_key=_get("FULLENRICH_API_KEY"),
        apollo_api_key=_get("APOLLO_API_KEY"),
        pdl_api_key=_get("PDL_API_KEY"),
        millionverifier_api_key=_get("MILLIONVERIFIER_API_KEY"),
        zerobounce_api_key=_get("ZEROBOUNCE_API_KEY"),
        neverbounce_api_key=_get("NEVERBOUNCE_API_KEY"),
        reoon_api_key=_get("REOON_API_KEY"),
        google_places_api_key=_get("GOOGLE_PLACES_API_KEY"),
        opencorporates_api_token=_get("OPENCORPORATES_API_TOKEN"),
        costs=costs,
        foreman_builder=_get("FOREMAN_BUILDER"),
        foreman_webhook_url=_get("FOREMAN_WEBHOOK_URL"),
        foreman_max_iterations=int(iterations) if iterations and iterations.isdigit() else 8,
        foreman_stuck_after=int(stuck) if stuck and stuck.isdigit() else 3,
        foreman_max_usd=_float("FOREMAN_MAX_USD"),
        foreman_usd_per_supervisor_call=_float("FOREMAN_USD_PER_SUPERVISOR_CALL"),
    )
