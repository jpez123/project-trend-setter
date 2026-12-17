"""Step 3 — the trend picker: turn a pile of candidates into 1-3 named themes.

This is where judgment lives. We feed the whole candidate pool to Hermes and
ask for cross-cutting *themes* (think "software factories", not "one blog
post"), each backed by at least two independent sources. Previously covered
themes are skipped using data/covered.json.

Run with: .venv/bin/python -m routine.pick [--file data/candidates-YYYY-MM-DD.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

from routine.config import Settings, load_settings
from routine.hermes_client import HermesError, ask
from routine.logging_setup import setup_logging

COVERED_FILE = "covered.json"
MIN_SUPPORTING_SOURCES = 2


# --------------------------------------------------------------------------- #
# state
# --------------------------------------------------------------------------- #


def load_covered(settings: Settings) -> list[dict]:
    path = settings.data_dir / COVERED_FILE
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def save_covered(settings: Settings, covered: list[dict]) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / COVERED_FILE).write_text(json.dumps(covered, indent=2))


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (name or "").lower()).strip()


def _name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm_name(a), _norm_name(b)).ratio()


def _recent_covered_names(covered: list[dict], limit: int = 12) -> list[str]:
    names: list[str] = []
    for entry in reversed(covered):
        name = entry.get("name", "")
        if name and name not in names:
            names.append(name)
        if len(names) >= limit:
            break
    return names


# --------------------------------------------------------------------------- #
# prompt
# --------------------------------------------------------------------------- #


def build_prompt(candidates: list[dict], settings: Settings, covered_names: list[str]) -> str:
    lines = []
    for i, c in enumerate(candidates):
        via = ",".join(c.get("found_via") or [])
        snippet = re.sub(r"\s+", " ", c.get("snippet") or "")[:220]
        lines.append(
            f"[{i}] ({via}; tier={c.get('tier')}; signal={c.get('points')}) "
            f"{c.get('title', '')} — {c.get('source', '')} — {snippet} — {c.get('url', '')}"
        )
    candidate_block = "\n".join(lines)
    covered_block = "\n".join(f"- {n}" for n in covered_names) or "(none yet)"

    return f"""You are a trend analyst writing for fullstack software engineers.

Below is this week's pool of candidate items (from Hacker News, GitHub, curated
dev feeds, and a gated web search). Your job: identify 1 to {settings.max_trends}
BIG TRENDS — cross-cutting themes in AI tools or workflows, not individual
articles or single repos.

What counts as a trend:
- ONE narrow, arguable claim about a shift in AI tools or workflows — specific
  enough that someone could disagree with it. Name it yourself from the evidence.
  Shape test (non-AI illustration): bad is "Tooling keeps getting better";
  good is "Pre-commit hooks are moving into CI because local checks can't be
  trusted." Broad umbrella themes swallow unrelated stories — don't write those.
- Supported by 2-4 candidates that all point at the SAME mechanism. They must come
  from DIFFERENT domains (not the same blog twice).
- A single tool or launch is NOT a trend. Neither is a grab-bag of five unrelated
  stories that merely share a buzzword.
- Practical for a fullstack engineer — something they can learn or try this week.
- Distinct from the themes already covered recently (skip those):
{covered_block}

Rules:
- 1 to {settings.max_trends} trends. One solid theme beats three padded ones.
- Do NOT invent URLs or sources; only reference candidate ids from the pool.
- Pick 2-4 candidate ids per theme, ONLY the ones that directly demonstrate the
  claim. If a candidate is merely "same category, different story", leave it out.
  Do not pad a theme to cover more of the pool.
- If the week is thin, return fewer trends.

Return ONLY valid JSON, no markdown fences, no commentary, in this exact shape:
{{"trends": [{{"name": "Short trend name", "thesis": "2-4 sentences on what is happening and why now", "why_it_matters": "1-2 sentences for a fullstack engineer", "practical_angle": "1-2 sentences: what to build or try, with a concrete resource or simple example in mind", "confidence": 0.0, "candidate_ids": [0, 1]}}]}}

CANDIDATE POOL ({len(candidates)} items, index: metadata — title — source — snippet — url):
{candidate_block}
"""


# --------------------------------------------------------------------------- #
# parsing + validation
# --------------------------------------------------------------------------- #


def _extract_json(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object found in response")
    return json.loads(cleaned[start:end + 1])


def _host(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def validate(payload: dict, candidates: list[dict], settings: Settings,
             covered: list[dict], log) -> list[dict]:
    raw_trends = payload.get("trends")
    if not isinstance(raw_trends, list):
        raise ValueError("response has no 'trends' list")

    out: list[dict] = []
    seen_names: list[str] = []
    covered_names = [e.get("name", "") for e in covered]

    for raw in raw_trends:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        thesis = str(raw.get("thesis") or "").strip()
        practical = str(raw.get("practical_angle") or "").strip()
        if not name or not thesis:
            log.warning("dropping trend with missing name/thesis: %r", raw.get("name"))
            continue
        if len(practical) < 20:
            log.warning("dropping trend %r: no practical angle / hands-on suggestion", name)
            continue

        ids_raw = raw.get("candidate_ids") or []
        ids: list[int] = []
        for value in ids_raw:
            try:
                idx = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= idx < len(candidates) and idx not in ids:
                ids.append(idx)
        if not ids:
            log.warning("dropping trend %r: no valid candidate ids", name)
            continue
        if len(ids) > 4:
            log.info("trend %r: clipping %d candidate ids to 4", name, len(ids))
            ids = ids[:4]

        sources = [candidates[i] for i in ids]
        distinct_hosts = {_host(s.get("url", "")) for s in sources} - {""}
        if len(distinct_hosts) < MIN_SUPPORTING_SOURCES:
            log.warning("dropping trend %r: only %d independent source(s)",
                        name, len(distinct_hosts))
            continue

        if any(_name_similarity(name, other) >= 0.8 for other in seen_names):
            log.info("dropping duplicate trend %r", name)
            continue
        if any(_name_similarity(name, old) >= 0.85 for old in covered_names):
            log.info("dropping already-covered trend %r", name)
            continue

        try:
            confidence = max(0.0, min(1.0, float(raw.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5

        out.append({
            "name": name,
            "thesis": thesis,
            "why_it_matters": str(raw.get("why_it_matters") or "").strip(),
            "practical_angle": practical,
            "confidence": round(confidence, 2),
            "candidate_ids": ids,
            "sources": [
                {
                    "title": s.get("title"),
                    "url": s.get("url"),
                    "source": s.get("source"),
                    "published_at": s.get("published_at"),
                    "found_via": s.get("found_via") or [],
                }
                for s in sources
            ],
        })
        seen_names.append(name)

    out.sort(key=lambda t: t["confidence"], reverse=True)
    clipped = out[: settings.max_trends]
    if len(out) > settings.max_trends:
        log.info("clipped %d trends down to max_trends=%d", len(out), settings.max_trends)
    return clipped


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #


def _latest_candidates(settings: Settings) -> Path | None:
    files = sorted(settings.data_dir.glob("candidates-*.json"))
    return files[-1] if files else None


def run(settings: Settings, log, candidates_path: Path | None = None) -> Path | None:
    path = candidates_path or _latest_candidates(settings)
    if path is None:
        log.error("No candidates file found in %s — run routine.research first", settings.data_dir)
        return None
    if not path.exists():
        log.error("Candidates file not found: %s", path)
        return None

    data = json.loads(path.read_text())
    candidates: list[dict] = data.get("candidates", [])
    if not candidates:
        log.error("Candidates file %s is empty", path)
        return None

    covered = load_covered(settings)
    covered_names = _recent_covered_names(covered)
    prompt = build_prompt(candidates, settings, covered_names)

    trends: list[dict] = []
    for attempt in (1, 2):
        reply = ask(prompt, settings, log, timeout=420)
        try:
            payload = _extract_json(reply)
            trends = validate(payload, candidates, settings, covered, log)
        except Exception as exc:  # noqa: BLE001
            log.warning("attempt %d: bad response (%s)", attempt, exc)
            if attempt == 1:
                prompt = prompt + "\n\nYour previous reply was not valid JSON. Return ONLY the JSON object."
                continue
        else:
            if trends:
                break
            log.warning("attempt %d: no valid trends after validation", attempt)

    if not trends:
        log.error("Trend picker produced no valid trends")
        return None

    stamp = path.stem.replace("candidates-", "")
    payload = {
        "week": stamp,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": settings.model,
        "provider": settings.provider,
        "candidates_file": str(path),
        "candidate_count": len(candidates),
        "trend_count": len(trends),
        "trends": trends,
    }
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.data_dir / f"trends-{stamp}.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    for t in trends:
        covered.append({
            "week": stamp,
            "name": t["name"],
            "urls": [s.get("url") for s in t["sources"]],
        })
    save_covered(settings, covered)

    log.info("Wrote %d trends to %s", len(trends), out_path)
    for t in trends:
        log.info("  - %s (confidence=%.2f, sources=%d)", t["name"], t["confidence"], len(t["sources"]))
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pick 1-3 AI trend themes from candidates")
    parser.add_argument("--file", type=Path, default=None, help="candidates JSON to use")
    args = parser.parse_args(argv)

    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    try:
        out = run(settings, log, args.file)
    except HermesError as exc:
        log.error("Hermes call failed: %s", exc)
        return 1
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
