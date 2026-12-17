"""Load settings and environment. One place for all the knobs."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path = ROOT / ".env") -> None:
    """Tiny .env loader so we don't need an extra dependency."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


ENV_REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _expand_env(value):
    """Recursively expand ${VAR} / ${VAR:-default} references in config values."""
    if isinstance(value, str):
        return ENV_REF_RE.sub(
            lambda m: os.environ.get(m.group(1)) or (m.group(2) or ""),
            value,
        )
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    return value


def _as_list(value) -> list[str]:
    """Accept a list, or a comma-separated string (handy when sourced from env)."""
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            out.extend(_as_list(item))
        return out
    return []


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    min_trends: int
    max_trends: int
    target_read_minutes: int
    lookback_days: int
    artifacts_dir: Path
    data_dir: Path
    logs_dir: Path
    recipients: list[str]
    sender: str
    artifacts_base_url: str
    research_queries: list[str]
    research_results_per_query: int
    research_backends: list[str]
    research_manual_urls: list[str]
    research_manual_topics: list[str]
    research_hn_min_points: int
    research_hn_hits_per_query: int
    research_github_topics: list[str]
    research_github_min_stars: int
    research_feeds: list[str]
    research_trusted_domains: list[str]
    research_blocked_domains: list[str]
    research_include_keywords: list[str]
    research_exclude_keywords: list[str]
    research_workflow_keywords: list[str]
    hermes_toolsets: str
    hero_mode: str


def load_settings(path: Path = ROOT / "config" / "settings.toml") -> Settings:
    load_env()
    with path.open("rb") as f:
        raw = _expand_env(tomllib.load(f))

    routine = raw.get("routine", {})
    paths = raw.get("paths", {})
    email = raw.get("email", {})
    research = raw.get("research", {})

    return Settings(
        provider=routine.get("provider", "openai"),
        model=routine.get("model", "gpt-4o-mini"),
        min_trends=int(routine.get("min_trends", 1)),
        max_trends=int(routine.get("max_trends", 3)),
        target_read_minutes=int(routine.get("target_read_minutes", 3)),
        lookback_days=int(routine.get("lookback_days", 7)),
        artifacts_dir=ROOT / paths.get("artifacts_dir", "artifacts"),
        data_dir=ROOT / paths.get("data_dir", "data"),
        logs_dir=ROOT / paths.get("logs_dir", "logs"),
        recipients=_as_list(email.get("recipients", [])),
        sender=email.get("sender", "trendsetter@example.com"),
        artifacts_base_url=email.get("artifacts_base_url", ""),
        research_queries=list(research.get("queries", [])),
        research_results_per_query=int(research.get("results_per_query", 8)),
        research_backends=list(research.get("backends", ["yahoo", "brave", "bing"])),
        research_manual_urls=list(research.get("manual_urls", [])),
        research_manual_topics=list(research.get("manual_topics", [])),
        research_hn_min_points=int(research.get("hn_min_points", 20)),
        research_hn_hits_per_query=int(research.get("hn_hits_per_query", 15)),
        research_github_topics=list(research.get("github_topics", [])),
        research_github_min_stars=int(research.get("github_min_stars", 50)),
        research_feeds=list(research.get("feeds", [])),
        research_trusted_domains=list(research.get("trusted_domains", [])),
        research_blocked_domains=list(research.get("blocked_domains", [])),
        research_include_keywords=list(research.get("include_keywords", [])),
        research_exclude_keywords=list(research.get("exclude_keywords", [])),
        research_workflow_keywords=list(research.get("workflow_keywords", [])),
        hermes_toolsets=str(routine.get("toolsets", "todo")),
        hero_mode=str(routine.get("hero_mode", "illustration")),
    )
