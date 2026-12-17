"""Step 4 — the report generator: turn trends into readable, voice-y articles.

One report per trend. Punchy, opinionated, readable in a few minutes, and
always with something hands-on to try. Output is structured JSON (headline,
intro, sections, practical, sources) so the renderer can template it without
regex surgery, plus a Markdown mirror for easy eyeballing.

Run with: .venv/bin/python -m routine.write [--file data/trends-YYYY-MM-DD.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from routine.config import Settings, load_settings
from routine.hermes_client import HermesError, ask
from routine.logging_setup import setup_logging

BANNED_PHRASES = [
    r"in today'?s", r"game[- ]?chang", r"\bdelve", r"\blandscape", r"\bleverage",
    r"\brobust\b", r"\bseamless", r"\bunlock", r"\bsupercharge", r"cutting[- ]edge",
    r"\brevolutioniz", r"\bharness\b", r"it'?s not just", r"here'?s the thing",
    r"the bottom line", r"let'?s dive", r"at the end of the day",
    r"this changes everything", r"the future of .{0,30} is here", r"\belevate\b",
    r"navigate the", r"in conclusion", r"\bultimately,",
    # LinkedIn-zinger constructions that make prose feel AI-written:
    r"\bis (just|nothing but) (a|an) \w+", r"\bis not (just )?(a|an) \w+",
    r"\bit'?s an? \w+ with an? \w+", r"\bthe quiet part\b", r"\bplot twist\b",
    r"\bthe real \w+ is\b", r"\bhere'?s the (kicker|catch|twist)\b",
    r"\blet me explain\b", r"\bthe answer is\b",
]
BANNED_RE = re.compile("|".join(BANNED_PHRASES), re.I)
MAX_EM_DASHES = 4

WORDS_PER_MINUTE = 200
MIN_WORDS = 400      # ~2 minutes
MAX_WORDS = 1000     # ~5 minutes

# Voice samples — deliberately about unrelated dev topics so they teach style,
# not subject matter.
VOICE_SAMPLES = """Example A:
Headline: The Database Is Faster Than Your Excuses, And It's Tired Of Being Blamed
Dek: We finally measured the thing everyone calls "the bottleneck." Reader, it was us.
Intro: Every team has one sacred scapegoat, and for most of us it's the database. It's slow. It's always slow. It's been slow since the incident nobody wants to talk about. So we pulled the query log, sat down, and had a long, quiet look at what actually happens on a Tuesday afternoon.
Body: Reader, it was a 400-line N+1 query from 2023, still wearing its original comment: // TODO: optimize later. Later never came. The database, for its part, has been sitting there doing exactly what it was told.
Body: You don't need to delete your ORM in a dramatic ceremony at standup. Open the query log, find the single worst offender, fix that one, go home. Your DBA will still be mad, just about different things.

Example B:
Headline: Report: Linter Now Fixes Code Without Asking, Coworkers Unsettled
Dek: The checks have stopped checking and started editing. Nobody remembers voting for this.
Intro: A linter used to be a friendly nag. A little underline, a little prod, easily ignored until Friday. Now it rewrites the whole file while you're getting coffee and dares you to be grateful.
Body: The part the conference talk skips: code that fixes itself is great right up until it fixes something nobody approved. Teams not currently yelling at git reflog treat the config like a contract. The rest of us treat it like vibes. Guess which team still has a reliable main branch.
"""


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9'’\-]+", text or ""))


def _report_text(report: dict) -> str:
    parts = [report.get("headline", ""), report.get("dek", ""), report.get("intro", "")]
    for section in report.get("sections") or []:
        parts.append(section.get("heading", ""))
        parts.append(section.get("body", ""))
    practical = report.get("practical") or {}
    parts.append(practical.get("heading", ""))
    parts.append(practical.get("body", ""))
    parts.extend(practical.get("steps") or [])
    parts.append(practical.get("code") or "")
    parts.append(report.get("key_takeaway") or "")
    return "\n".join(p for p in parts if p)


def _style_violations(text: str) -> list[str]:
    """Hard-fail on AI-tell phrases and em-dash stacking."""
    hits = sorted({m.group(0).lower() for m in BANNED_RE.finditer(text or "")})
    if (text or "").count("\u2014") > MAX_EM_DASHES:
        hits.append("too many em dashes")
    return hits


def _strip_fences(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned


def _extract_json(text: str) -> dict:
    cleaned = _strip_fences(text)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object found in response")
    return json.loads(cleaned[start:end + 1])


def _load_candidates_for(settings: Settings, trend_file: dict) -> list[dict]:
    path = Path(trend_file.get("candidates_file") or "")
    if not path.is_absolute():
        path = Path(settings.data_dir.parent) / path if str(path) else path
    if not path.exists():
        # fall back to the dated candidates file for the same week
        path = settings.data_dir / f"candidates-{trend_file.get('week')}.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text()).get("candidates", [])
    except Exception:  # noqa: BLE001
        return []


# --------------------------------------------------------------------------- #
# prompt
# --------------------------------------------------------------------------- #


def build_prompt(trend: dict, settings: Settings, candidate_snippets: list[dict]) -> str:
    target_words = settings.target_read_minutes * WORDS_PER_MINUTE
    sources_block = "\n".join(
        f"- {s.get('title', '')} — {s.get('url', '')} ({s.get('source', '')})"
        + (f"\n  snippet: {s.get('snippet', '')[:220]}" if s.get("snippet") else "")
        for s in candidate_snippets
    )
    return f"""You are writing a short feature for fullstack software engineers in the
voice of a Kotaku staff writer: blunt, funny, opinionated, allergic to corporate
prose. This is a blog with attitude, not a newsletter and not a press release.

STUDY THESE VOICE SAMPLES. They are about unrelated topics on purpose — steal the
rhythm, the attitude, the headline shape, the short paragraphs, and the dry
asides. Do not reuse their subject matter.

{VOICE_SAMPLES}

HOW TO WRITE IT:
- Headline: declarative and opinionated. Steal a Kotaku shape — a colon plus a
  quoted reaction, a weary parenthetical aside ("..., If You Can Remember It
  Exists"), or a flat fact delivered with side-eye. Never a generic noun phrase
  like "The Rise of Agentic Workflows".
- Dek: one sentence, same attitude, sets up the joke or the stakes.
- Intro: open with a blunt claim, a tiny scene, or a number that lands. No
  throat-clearing, no "In this article", no rhetorical-question bait.
- Talk to the reader ("you", "we"). Take a position. Include at least one dry
  joke or snarky aside that a human would actually write, and one concrete
  specific detail (a product name, number, or version from the sources).
- COHERENCE: this is ONE story about ONE claim, not a roundup. Pick the 1-2
  sources that best prove the thesis and drill into them. A source that is
  merely "also in the same category" is NOT evidence — ignore it. Every section
  must advance the same argument; if you can swap in an unrelated story and the
  piece still works, the section is off-topic.
- Short paragraphs: 1-3 sentences, occasionally a one-line paragraph for punch.
- Write like a reporter with the facts and a grudge, NOT a motivational speaker.
  Explain concrete things (what shipped, who did it, what it cost, how it works).
  Most paragraphs should inform; only some get to be funny.
- Joke budget: at most 2-3 asides in the whole piece. Do not end every paragraph
  with a punchline. If every other sentence is a zinger, delete half of them.
- Vary sentence length. Never let three sentences in a row be under 12 words;
  each section needs at least one longer explanatory sentence.
- Banned zinger shapes: "X is just a Y with Z", "X is not Y, it's Z", "the real
  X is Y", "the quiet part", "plot twist", "the answer is", "here's the kicker",
  "let me explain". Do not coin aphorisms.
- Subheadings: short and playful, not textbook labels.
- Banned prose (these scream AI and are hard-fail): "in today's", "game-changer",
  "delve", "landscape", "leverage", "robust", "seamless", "unlock", "supercharge",
  "cutting-edge", "revolutionize", "harness", "it's not just X, it's Y",
  "here's the thing", "the bottom line", "let's dive", "at the end of the day",
  "this changes everything", "the future of X is here", "elevate", "navigate the",
  "in conclusion", "ultimately,". Do not stack em dashes (max 4 in the whole piece).
- No moralizing fake-deep wrap-up. The key takeaway should be one sharp, specific
  sentence — a verdict, not a slogan.

NOW WRITE ABOUT THIS TREND:
Name: {trend.get('name', '')}
Thesis: {trend.get('thesis', '')}
Why it matters: {trend.get('why_it_matters', '')}
Practical angle: {trend.get('practical_angle', '')}

Supporting sources (ground your claims in these — do not invent facts, numbers,
or URLs beyond them. Use only the ones that directly support the thesis):
{sources_block or '(no extra sources provided)'}

Requirements:
- Target {target_words} words total ({MIN_WORDS}-{MAX_WORDS} words, i.e. 2-5 minutes).
- Structure: headline, one-sentence dek, intro, 2-4 body sections with playful
  subheadings, then a "practical" section that gives the reader something concrete
  to try — a real resource from the sources PLUS a simple example. If a code
  snippet helps, include a short one (under 20 lines). Steps should be short and
  actionable.
- The practical section must name at least one real resource from the supporting
  sources (a repo, API, docs page, tool) and a simple experiment the reader can run.
- End with a one-sentence key takeaway.
- No markdown fences around your response. No commentary before or after.

Return ONLY valid JSON, no markdown fences, in this exact shape:
{{"headline": "...", "dek": "...", "intro": "...", "sections": [{{"heading": "...", "body": "..."}}], "practical": {{"heading": "...", "body": "...", "steps": ["..."], "code": "optional short snippet or empty string", "resource_url": "url from the supporting sources if applicable or empty string"}}, "key_takeaway": "..."}}
"""


# --------------------------------------------------------------------------- #
# validation + retry
# --------------------------------------------------------------------------- #


def validate_report(report: dict, trend: dict, log) -> dict:
    """Ensure the report has the required shape and sits in the word window."""
    if not isinstance(report, dict):
        raise ValueError("report is not an object")

    headline = str(report.get("headline") or "").strip()
    intro = str(report.get("intro") or "").strip()
    if not headline or not intro:
        raise ValueError("missing headline or intro")

    sections = []
    for raw in report.get("sections") or []:
        if not isinstance(raw, dict):
            continue
        heading = str(raw.get("heading") or "").strip()
        body = str(raw.get("body") or "").strip()
        if heading and body:
            sections.append({"heading": heading, "body": body})
    if len(sections) < 2:
        raise ValueError("need at least 2 body sections")

    practical_raw = report.get("practical") or {}
    practical = {
        "heading": str(practical_raw.get("heading") or "Try it this week").strip(),
        "body": str(practical_raw.get("body") or "").strip(),
        "steps": [str(s).strip() for s in (practical_raw.get("steps") or []) if str(s).strip()],
        "code": str(practical_raw.get("code") or "").strip(),
        "resource_url": str(practical_raw.get("resource_url") or "").strip(),
    }
    if not practical["body"]:
        raise ValueError("missing practical body")
    if not practical["steps"] and not practical["code"]:
        raise ValueError("practical section has no steps or code example")

    cleaned = {
        "headline": headline,
        "dek": str(report.get("dek") or "").strip(),
        "intro": intro,
        "sections": sections,
        "practical": practical,
        "key_takeaway": str(report.get("key_takeaway") or "").strip(),
    }

    violations = _style_violations(_report_text(cleaned))
    if violations:
        raise ValueError("AI-tell phrasing found: " + ", ".join(violations))

    words = _word_count(_report_text(cleaned))
    if words < MIN_WORDS or words > MAX_WORDS:
        raise ValueError(f"length {words} words outside {MIN_WORDS}-{MAX_WORDS}")
    log.info("report %r: %d words (~%d min)", trend.get("name", ""), words,
             max(1, round(words / WORDS_PER_MINUTE)))
    return cleaned


def generate_report(trend: dict, settings: Settings, candidate_snippets: list[dict], log) -> dict:
    prompt = build_prompt(trend, settings, candidate_snippets)
    last_err: Exception | None = None
    for attempt in (1, 2):
        reply = ask(prompt, settings, log, timeout=420)
        try:
            report = validate_report(_extract_json(reply), trend, log)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            log.warning("attempt %d for %r: %s", attempt, trend.get("name"), exc)
            prompt = prompt + (
                f"\n\nYour previous reply failed validation: {exc}. "
                "Return ONLY the JSON object, with 2-4 body sections, a practical "
                f"section with steps, and total length between {MIN_WORDS} and {MAX_WORDS} words."
            )
            continue
        report["sources"] = trend.get("sources") or []
        return report
    raise ValueError(f"could not generate a valid report for {trend.get('name')!r}: {last_err}")


# --------------------------------------------------------------------------- #
# markdown mirror
# --------------------------------------------------------------------------- #


def report_to_markdown(week: str, reports: list[dict]) -> str:
    lines = [f"# Trend Setter — week of {week}", ""]
    for r in reports:
        lines += [
            f"## {r['headline']}",
            f"*{r['dek']}*" if r.get("dek") else "",
            "",
            r["intro"],
            "",
        ]
        for section in r["sections"]:
            lines += [f"### {section['heading']}", section["body"], ""]
        practical = r["practical"]
        lines += [f"### {practical['heading']}", practical["body"], ""]
        if practical.get("steps"):
            lines += [f"- {s}" for s in practical["steps"]]
            lines.append("")
        if practical.get("code"):
            lines += ["```", practical["code"], "```", ""]
        if practical.get("resource_url"):
            lines += [f"Resource: {practical['resource_url']}", ""]
        if r.get("key_takeaway"):
            lines += [f"**Takeaway:** {r['key_takeaway']}", ""]
        if r.get("sources"):
            lines.append("Sources:")
            lines += [f"- [{s.get('title') or s.get('url')}]({s.get('url')})" for s in r["sources"]]
            lines.append("")
        lines.append(f"_{r.get('word_count', 0)} words (~{r.get('reading_minutes', 0)} min)_")
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #


def _latest_trends(settings: Settings) -> Path | None:
    files = sorted(settings.data_dir.glob("trends-*.json"))
    return files[-1] if files else None


def run(settings: Settings, log, trends_path: Path | None = None) -> Path | None:
    path = trends_path or _latest_trends(settings)
    if path is None:
        log.error("No trends file found in %s — run routine.pick first", settings.data_dir)
        return None
    if not path.exists():
        log.error("Trends file not found: %s", path)
        return None

    trend_file = json.loads(path.read_text())
    trends = trend_file.get("trends") or []
    if not trends:
        log.error("Trends file %s has no trends", path)
        return None

    candidates = _load_candidates_for(settings, trend_file)
    reports: list[dict] = []

    for trend in trends:
        snippets: list[dict] = []
        if candidates and trend.get("candidate_ids"):
            for idx in trend["candidate_ids"]:
                if 0 <= idx < len(candidates):
                    c = candidates[idx]
                    snippets.append({
                        "title": c.get("title"),
                        "url": c.get("url"),
                        "source": c.get("source"),
                        "snippet": c.get("snippet"),
                    })
        if not snippets:
            snippets = trend.get("sources") or []

        try:
            report = generate_report(trend, settings, snippets, log)
        except (HermesError, ValueError) as exc:
            log.error("skipping trend %r: %s", trend.get("name"), exc)
            continue

        words = _word_count(_report_text(report))
        report["trend_name"] = trend.get("name")
        report["confidence"] = trend.get("confidence")
        report["word_count"] = words
        report["reading_minutes"] = max(1, round(words / WORDS_PER_MINUTE))
        reports.append(report)

    if not reports:
        log.error("No reports generated")
        return None

    stamp = path.stem.replace("trends-", "")
    payload = {
        "week": stamp,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": settings.model,
        "provider": settings.provider,
        "trends_file": str(path),
        "report_count": len(reports),
        "reports": reports,
    }
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    out_json = settings.data_dir / f"reports-{stamp}.json"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    out_md = settings.data_dir / f"reports-{stamp}.md"
    out_md.write_text(report_to_markdown(stamp, reports))

    log.info("Wrote %d reports to %s (+ %s)", len(reports), out_json, out_md.name)
    return out_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate voice-y reports from picked trends")
    parser.add_argument("--file", type=Path, default=None, help="trends JSON to use")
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
