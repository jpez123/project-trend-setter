"""Step 2 — the research pass: cast a wide net, save what we catch.

Runs the configured queries through ddgs (the same no-API-key provider Hermes'
own `web_search` tool uses), strips stale/duplicate/ad noise, merges manual
overrides, and dumps a dated JSON file in data/.

Run with: .venv/bin/python -m routine.research
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from routine.config import Settings, load_settings
from routine.logging_setup import setup_logging

TRACKING_PARAMS = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "ref_src"}
AD_URL_MARKERS = ("bing.com/aclick", "doubleclick.net", "googleadservices.com")
REL_AGE_RE = re.compile(r"^\s*(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", re.I)


@dataclass
class Candidate:
    title: str
    url: str
    source: str
    snippet: str
    queries: list[str] = field(default_factory=list)
    published_hint: str | None = None
    first_seen_at: str | None = None


def _ddgs_timelimit(days: int) -> str:
    if days <= 1:
        return "d"
    if days <= 7:
        return "w"
    if days <= 31:
        return "m"
    return "y"


def _canonical_url(url: str) -> str:
    """Drop tracking params + fragments so the same page dedupes cleanly."""
    parts = urlsplit(url)
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def _is_usable_url(url: str) -> bool:
    """Only keep absolute http(s) links, and drop ad/clicktracker junk."""
    if not url or not url.lower().startswith(("http://", "https://")):
        return False
    return not any(marker in url.lower() for marker in AD_URL_MARKERS)


def _age_to_date(snippet: str, now: datetime) -> tuple[str | None, datetime | None]:
    """ddgs snippets often start with '3 days ago - ...'. Turn that into a hint."""
    m = REL_AGE_RE.match(snippet or "")
    if not m:
        return None, None
    n = int(m.group(1))
    unit = m.group(2).lower()
    deltas = {
        "minute": timedelta(minutes=n),
        "hour": timedelta(hours=n),
        "day": timedelta(days=n),
        "week": timedelta(weeks=n),
        "month": timedelta(days=30 * n),
        "year": timedelta(days=365 * n),
    }
    approx = now - deltas[unit]
    return f"{n} {unit}{'s' if n != 1 else ''} ago", approx


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _title_key(a), _title_key(b)).ratio()


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (title or "").lower()).strip()


def _domain(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _search(query: str, settings: Settings, log) -> list[dict]:
    """Run one query through ddgs, trying configured backends in order."""
    from ddgs import DDGS

    timelimit = _ddgs_timelimit(settings.lookback_days)
    last_err: Exception | None = None
    for backend in settings.research_backends:
        try:
            results = DDGS(timeout=15).text(
                query,
                max_results=settings.research_results_per_query,
                backend=backend,
                timelimit=timelimit,
            )
        except Exception as exc:  # noqa: BLE001 — provider errors are noisy
            last_err = exc
            log.debug("backend=%s query=%r failed: %s", backend, query, exc)
            continue
        if results:
            log.info("query=%r backend=%s hits=%d", query, backend, len(results))
            return results
        log.debug("backend=%s query=%r returned nothing", backend, query)

    if last_err is not None:
        log.warning("query=%r failed on all backends: %s", query, last_err)
    else:
        log.warning("query=%r returned no results", query)
    return []


def _merge(into: dict[str, Candidate], item: Candidate, log) -> None:
    """Dedupe by canonical URL, then by near-identical title."""
    if not _is_usable_url(item.url):
        log.debug("dropping unusable url: %s", item.url)
        return
    key = _canonical_url(item.url)
    existing = into.get(key)
    if existing:
        existing.queries.extend(q for q in item.queries if q not in existing.queries)
        if len(item.snippet) > len(existing.snippet):
            existing.snippet = item.snippet
        return

    for other in into.values():
        if _similar(other.title, item.title) >= 0.85:
            other.queries.extend(q for q in item.queries if q not in other.queries)
            if len(item.snippet) > len(other.snippet):
                other.snippet = item.snippet
            return

    into[key] = item


def collect(settings: Settings, log) -> list[Candidate]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=settings.lookback_days)

    queries = list(settings.research_queries) + list(settings.research_manual_topics)
    if not queries and not settings.research_manual_urls:
        log.error("No research queries configured — nothing to search for")
        return []

    pool: dict[str, Candidate] = {}

    for query in queries:
        for hit in _search(query, settings, log):
            title = str(hit.get("title") or "").strip()
            url = str(hit.get("href") or hit.get("url") or "").strip()
            snippet = str(hit.get("body") or "").strip()
            hint, approx = _age_to_date(snippet, now)
            if approx is not None and approx < cutoff:
                log.debug("dropping stale result (%s): %s", hint, title)
                continue
            _merge(
                pool,
                Candidate(
                    title=title,
                    url=url,
                    source=_domain(url),
                    snippet=snippet,
                    queries=[query],
                    published_hint=hint,
                    first_seen_at=now.isoformat(),
                ),
                log,
            )

    for url in settings.research_manual_urls:
        url = url.strip()
        if not url:
            continue
        title = _domain(url) or url
        _merge(
            pool,
            Candidate(
                title=title,
                url=url,
                source=_domain(url),
                snippet="(manual override)",
                queries=["manual_urls"],
                first_seen_at=now.isoformat(),
            ),
            log,
        )

    return sorted(pool.values(), key=lambda c: len(c.queries), reverse=True)


def run(settings: Settings, log) -> Path | None:
    targets = list(settings.research_backends)
    log.info("Research starting — %d queries, backends=%s, lookback=%dd",
             len(settings.research_queries) + len(settings.research_manual_topics),
             ",".join(targets), settings.lookback_days)

    candidates = collect(settings, log)
    if not candidates:
        log.error("Research pass returned zero candidates")
        return None

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "lookback_days": settings.lookback_days,
        "queries": list(settings.research_queries) + list(settings.research_manual_topics),
        "backends": targets,
        "count": len(candidates),
        "candidates": [asdict(c) for c in candidates],
    }
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.data_dir / f"candidates-{stamp}.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    log.info("Wrote %d candidates to %s", len(candidates), out_path)
    return out_path


def main() -> int:
    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    out = run(settings, log)
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
