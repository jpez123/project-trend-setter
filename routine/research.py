"""Step 2 — the research pass: cast a wide net, save what we catch.

High-signal structured sources first (Hacker News, GitHub, curated RSS/Atom
feeds), then a domain-gated ddgs web search as a supplement. Everything is
normalized, recency-filtered, deduped, and dumped to a dated JSON file in data/.

Run with: .venv/bin/python -m routine.research
"""

from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from routine.config import Settings, load_settings
from routine.logging_setup import setup_logging

TRACKING_PARAMS = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "ref_src"}
AD_URL_MARKERS = ("bing.com/aclick", "doubleclick.net", "googleadservices.com")
REL_AGE_RE = re.compile(r"^\s*(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", re.I)
# "Top 10 ...", "Best AI tools 2026", "100 Coolest ..." — listicle shape.
LISTICLE_RE = re.compile(
    r"^\s*(the\s+)?(top|best)\s+\d+\b|\b(top|best)\s+\d+\b|\b\d+\s+(best|top|greatest|coolest)\b",
    re.I,
)
UA = "trend-setter/0.1 (+https://github.com/jpez123/project-trend-setter)"

# Which sources are considered primary / higher signal when ranking.
TIER_PRIMARY = 3
TIER_COMMUNITY = 2
TIER_SEARCH = 1


@dataclass
class Candidate:
    title: str
    url: str
    source: str
    snippet: str
    found_via: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    published_at: str | None = None
    published_hint: str | None = None
    points: int | None = None
    tier: int = TIER_SEARCH
    keyword_hits: int = 0
    first_seen_at: str | None = None


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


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


def _domain(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _domain_matches(domain: str, allowed: list[str]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in allowed)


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


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (title or "").lower()).strip()


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _title_key(a), _title_key(b)).ratio()


def _is_listicle(title: str) -> bool:
    return bool(LISTICLE_RE.search(title or ""))


# Repo descriptions that are guides/lists rather than actual tools.
GUIDE_RE = re.compile(
    r"\b(awesome|curated list|collection of|guide|guidebook|cookbook|roadmap|"
    r"tutorial|interview|cheat ?sheet|resources|learning path|how to become)\b",
    re.I,
)


def _kw_pattern(kw: str) -> re.Pattern[str]:
    """Word-boundary prefix match: short keywords need a real boundary, long
    ones match stems ("orchestrat" -> orchestration)."""
    escaped = re.escape(kw.lower())
    tail = r"\b" if len(kw) <= 3 else ""
    return re.compile(rf"\b{escaped}{tail}", re.I)


def _keyword_hits(text: str, keywords: list[str]) -> int:
    return sum(1 for kw in keywords if _kw_pattern(kw).search(text))


def _passes_relevance(settings: Settings, title: str, snippet: str, log) -> bool:
    """Include/exclude gates: must look like an AI/dev tool or workflow, not news noise."""
    text = f"{title} {snippet}"
    if _keyword_hits(text, settings.research_exclude_keywords):
        log.debug("excluded by keyword: %s", title)
        return False
    if settings.research_include_keywords and not _keyword_hits(text, settings.research_include_keywords):
        log.debug("no include keyword: %s", title)
        return False
    return True


def _merge(into: dict[str, Candidate], item: Candidate, settings: Settings, log) -> None:
    """Dedupe by canonical URL, then by near-identical title."""
    if not _is_usable_url(item.url):
        log.debug("dropping unusable url: %s", item.url)
        return
    if _is_listicle(item.title):
        log.debug("dropping listicle: %s", item.title)
        return
    if "manual" not in item.found_via and not _passes_relevance(settings, item.title, item.snippet, log):
        return
    item.keyword_hits = (
        _keyword_hits(f"{item.title} {item.snippet}", settings.research_include_keywords)
        + 2 * _keyword_hits(f"{item.title} {item.snippet}", settings.research_workflow_keywords)
    )

    key = _canonical_url(item.url)
    existing = into.get(key)
    if existing is None:
        for other in into.values():
            if _similar(other.title, item.title) >= 0.85:
                existing = other
                break
    if existing:
        existing.found_via.extend(v for v in item.found_via if v not in existing.found_via)
        existing.queries.extend(q for q in item.queries if q not in existing.queries)
        if len(item.snippet) > len(existing.snippet):
            existing.snippet = item.snippet
        existing.tier = max(existing.tier, item.tier)
        existing.keyword_hits = max(existing.keyword_hits, item.keyword_hits)
        if item.points is not None:
            existing.points = max(existing.points or 0, item.points)
        if not existing.published_at and item.published_at:
            existing.published_at = item.published_at
        return

    into[key] = item


# --------------------------------------------------------------------------- #
# sources
# --------------------------------------------------------------------------- #


def from_hackernews(settings: Settings, log, now: datetime, cutoff: datetime) -> list[Candidate]:
    """Hacker News via Algolia API — real timestamps, community-vetted links."""
    out: list[Candidate] = []
    cutoff_ts = int(cutoff.timestamp())
    for query in _queries(settings):
        params = {
            "query": query,
            "tags": "story",
            "hitsPerPage": settings.research_hn_hits_per_query,
            "numericFilters": f"created_at_i>{cutoff_ts},points>={settings.research_hn_min_points}",
        }
        try:
            resp = requests.get(
                "https://hn.algolia.com/api/v1/search_by_date",
                params=params, headers={"User-Agent": UA}, timeout=20,
            )
            resp.raise_for_status()
            hits = resp.json().get("hits", [])
        except Exception as exc:  # noqa: BLE001
            log.warning("HN query=%r failed: %s", query, exc)
            continue
        log.info("HN query=%r hits=%d", query, len(hits))
        for hit in hits:
            url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
            title = str(hit.get("title") or "").strip()
            out.append(Candidate(
                title=title,
                url=str(url),
                source=_domain(str(url)),
                snippet=f"{hit.get('points', 0)} points on Hacker News — {hit.get('num_comments', 0)} comments",
                found_via=["hackernews"],
                queries=[query],
                published_at=hit.get("created_at"),
                points=int(hit.get("points") or 0),
                tier=TIER_COMMUNITY,
                first_seen_at=now.isoformat(),
            ))
    return out


def from_github(settings: Settings, log, now: datetime, cutoff: datetime) -> list[Candidate]:
    """GitHub search API — recently pushed repos in AI/dev-tooling topics."""
    out: list[Candidate] = []
    if not settings.research_github_topics:
        return out
    since = cutoff.strftime("%Y-%m-%d")
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    items: list[tuple[str, dict]] = []
    for topic in settings.research_github_topics:
        # GitHub search doesn't support OR on topic: qualifiers — one query per topic.
        # "created:" (not "pushed:") surfaces genuinely new projects, i.e. trends.
        params = {
            "q": f"topic:{topic} created:>{since} stars:>={settings.research_github_min_stars}",
            "sort": "stars",
            "order": "desc",
            "per_page": 10,
        }
        try:
            resp = requests.get(
                "https://api.github.com/search/repositories",
                params=params, headers=headers, timeout=20,
            )
            resp.raise_for_status()
            found = resp.json().get("items", [])
        except Exception as exc:  # noqa: BLE001
            log.warning("GitHub topic=%r failed: %s", topic, exc)
            continue
        log.info("GitHub topic=%r repos=%d", topic, len(found))
        items.extend((topic, repo) for repo in found)
    log.info("GitHub total repos=%d", len(items))
    for topic, repo in items:
        description = str(repo.get("description") or "").strip()
        if GUIDE_RE.search(description) or GUIDE_RE.search(str(repo.get("full_name") or "")):
            log.debug("dropping guide/list repo: %s — %s", repo.get("full_name"), description[:80])
            continue
        topics = ",".join(repo.get("topics") or [])
        out.append(Candidate(
            title=str(repo.get("full_name") or "").strip(),
            url=str(repo.get("html_url") or ""),
            source="github.com",
            snippet=(f"{description} — {repo.get('stargazers_count', 0)}★"
                     + (f" — topics: {topics}" if topics else "")),
            found_via=["github"],
            queries=[topic],
            published_at=repo.get("pushed_at"),
            points=int(repo.get("stargazers_count") or 0),
            tier=TIER_PRIMARY,
            first_seen_at=now.isoformat(),
        ))
    return out


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _feed_date(entry: ET.Element) -> datetime | None:
    for child in entry:
        if _local_tag(child.tag) in {"published", "updated", "date", "pubdate"} and child.text:
            try:
                return parsedate_to_datetime(child.text)
            except Exception:  # noqa: BLE001
                try:
                    return datetime.fromisoformat(child.text.replace("Z", "+00:00"))
                except Exception:  # noqa: BLE001
                    continue
    return None


def _feed_link(entry: ET.Element) -> str:
    for child in entry:
        if _local_tag(child.tag) == "link":
            href = child.attrib.get("href")
            if href:
                return href
            if child.text:
                return child.text.strip()
    return ""


def from_feeds(settings: Settings, log, now: datetime, cutoff: datetime) -> list[Candidate]:
    """Curated RSS/Atom feeds — primary sources and reputable dev press."""
    out: list[Candidate] = []
    for feed_url in settings.research_feeds:
        try:
            resp = requests.get(feed_url, headers={"User-Agent": UA}, timeout=20)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
        except Exception as exc:  # noqa: BLE001
            log.warning("feed %s failed: %s", feed_url, exc)
            continue
        entries = [e for e in root.iter() if _local_tag(e.tag) == "entry" or _local_tag(e.tag) == "item"]
        kept = 0
        for entry in entries:
            title = ""
            snippet = ""
            for child in entry:
                name = _local_tag(child.tag)
                if name == "title" and child.text:
                    title = child.text.strip()
                elif name in {"summary", "description", "content"} and child.text and not snippet:
                    snippet = re.sub(r"<[^>]+>", " ", child.text).strip()[:300]
            link = _feed_link(entry)
            if not title or not link:
                continue
            published = _feed_date(entry)
            if published is not None and published < cutoff:
                continue
            out.append(Candidate(
                title=title,
                url=link,
                source=_domain(link),
                snippet=snippet,
                found_via=[f"feed:{_domain(feed_url)}"],
                published_at=published.isoformat() if published else None,
                tier=TIER_PRIMARY,
                first_seen_at=now.isoformat(),
            ))
            kept += 1
        log.info("feed %s entries=%d kept=%d", _domain(feed_url), len(entries), kept)
    return out


def _ddgs_search(query: str, settings: Settings, log) -> list[dict]:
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
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            log.debug("backend=%s query=%r failed: %s", backend, query, exc)
            continue
        if results:
            return results
    if last_err is not None:
        log.warning("query=%r failed on all backends: %s", query, last_err)
    return []


def from_search(settings: Settings, log, now: datetime, cutoff: datetime) -> list[Candidate]:
    """ddgs supplement — only kept if the domain is trusted and not blocked."""
    out: list[Candidate] = []
    for query in _queries(settings):
        hits = _ddgs_search(query, settings, log)
        kept = 0
        for hit in hits:
            url = str(hit.get("href") or hit.get("url") or "").strip()
            title = str(hit.get("title") or "").strip()
            snippet = str(hit.get("body") or "").strip()
            domain = _domain(url)
            if not domain:
                continue
            if _domain_matches(domain, settings.research_blocked_domains):
                log.debug("blocked domain %s (%s)", domain, title)
                continue
            if settings.research_trusted_domains and not _domain_matches(domain, settings.research_trusted_domains):
                log.debug("untrusted domain %s (%s)", domain, title)
                continue
            hint, approx = _age_to_date(snippet, now)
            if approx is not None and approx < cutoff:
                log.debug("stale (%s): %s", hint, title)
                continue
            out.append(Candidate(
                title=title,
                url=url,
                source=domain,
                snippet=snippet,
                found_via=["ddgs"],
                queries=[query],
                published_hint=hint,
                published_at=approx.isoformat() if approx else None,
                tier=TIER_SEARCH,
                first_seen_at=now.isoformat(),
            ))
            kept += 1
        log.info("ddgs query=%r hits=%d trusted=%d", query, len(hits), kept)
    return out


# --------------------------------------------------------------------------- #
# assembly
# --------------------------------------------------------------------------- #


def _queries(settings: Settings) -> list[str]:
    """Configured queries plus any manual topics (which act like extra queries)."""
    return list(settings.research_queries) + list(settings.research_manual_topics)


def collect(settings: Settings, log) -> list[Candidate]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=settings.lookback_days)
    pool: dict[str, Candidate] = {}

    batches = [
        ("hackernews", lambda: from_hackernews(settings, log, now, cutoff)),
        ("github", lambda: from_github(settings, log, now, cutoff)),
        ("feeds", lambda: from_feeds(settings, log, now, cutoff)),
        ("ddgs", lambda: from_search(settings, log, now, cutoff)),
    ]
    for name, fn in batches:
        try:
            items = fn()
        except Exception as exc:  # noqa: BLE001 — one bad source never kills the run
            log.error("source %s crashed: %s", name, exc)
            continue
        log.info("source %s -> %d raw candidates", name, len(items))
        for item in items:
            _merge(pool, item, settings, log)

    for url in settings.research_manual_urls:
        url = url.strip()
        if not url:
            continue
        _merge(pool, Candidate(
            title=_domain(url) or url,
            url=url,
            source=_domain(url),
            snippet="(manual override)",
            found_via=["manual"],
            queries=["manual_urls"],
            tier=TIER_PRIMARY,
            first_seen_at=now.isoformat(),
        ), settings, log)

    # Rank: corroboration first, then source tier, then relevance gate, then signal.
    # keyword_hits is deliberately a small boost, not the main sort key — otherwise
    # keyword-stuffed spam repos outrank real projects.
    return sorted(
        pool.values(),
        key=lambda c: (
            len(c.found_via), c.tier, 1 if c.keyword_hits >= 2 else 0, c.points or 0,
        ),
        reverse=True,
    )


def run(settings: Settings, log) -> Path | None:
    log.info(
        "Research starting — queries=%d feeds=%d github_topics=%d lookback=%dd",
        len(_queries(settings)), len(settings.research_feeds),
        len(settings.research_github_topics), settings.lookback_days,
    )
    candidates = collect(settings, log)
    if not candidates:
        log.error("Research pass returned zero candidates")
        return None

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "lookback_days": settings.lookback_days,
        "queries": _queries(settings),
        "sources": ["hackernews", "github", "feeds", "ddgs", "manual"],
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
