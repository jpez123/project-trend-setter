"""Step 5 — render reports into pretty, self-contained HTML artifacts.

Each trend becomes artifacts/<week>/<slug>/index.html with a deterministic SVG
hero image next to it (relative path, so the folder is portable), plus a weekly
index page. CSS is inlined so each page is one file + one image.

Run with: .venv/bin/python -m routine.render [--file data/reports-YYYY-MM-DD.json]
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from routine.config import Settings, load_settings
from routine.logging_setup import setup_logging

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT / "templates"

# Hero palettes: [bg, shapeA, shapeB, accent]
PALETTES = [
    ("#14141b", "#2b6cb0", "#7c3aed", "#f6ad55"),
    ("#101820", "#0f766e", "#0284c7", "#fbbf24"),
    ("#1a1420", "#9d174d", "#7c3aed", "#38bdf8"),
    ("#0f172a", "#1d4ed8", "#0ea5e9", "#f472b6"),
    ("#18181b", "#b91c1c", "#f97316", "#fde68a"),
    ("#111827", "#065f46", "#10b981", "#a7f3d0"),
]


# --------------------------------------------------------------------------- #
# text helpers
# --------------------------------------------------------------------------- #


def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    slug = slug[:max_len].rstrip("-")
    return slug or "report"


INLINE_CODE_RE = re.compile(r"`([^`]+)`")
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def _inline(text: str) -> str:
    """Escape and apply a tiny, safe subset of markdown."""
    out = html.escape(text)
    out = INLINE_CODE_RE.sub(lambda m: f"<code>{m.group(1)}</code>", out)
    out = BOLD_RE.sub(lambda m: f"<strong>{m.group(1)}</strong>", out)
    out = ITALIC_RE.sub(lambda m: f"<em>{m.group(1)}</em>", out)
    return out


def body_to_html(text: str) -> str:
    """Paragraphs on blank lines; single newlines become <br>."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    rendered = []
    for p in paragraphs:
        rendered.append("<p>" + _inline(p).replace("\n", "<br>") + "</p>")
    return "\n".join(rendered)


# --------------------------------------------------------------------------- #
# hero art (deterministic SVG, no API keys, a few KB)
# --------------------------------------------------------------------------- #


def make_hero_svg(headline: str) -> str:
    digest = hashlib.sha256((headline or "").encode()).hexdigest()
    bg, a, b, accent = PALETTES[int(digest[:2], 16) % len(PALETTES)]
    n = [int(digest[i:i + 4], 16) for i in range(2, 18, 4)]

    balls = []
    for i, seed in enumerate(n[:4]):
        cx = 140 + (seed % 900)
        cy = 120 + ((seed // 7) % 380)
        r = 70 + (seed % 150)
        color = [a, b, accent, a][i]
        opacity = round(0.55 + ((seed % 35) / 100), 2)
        balls.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}" opacity="{opacity}"/>')

    bars = []
    for i in range(3):
        w = 380 + (n[i] % 420)
        y = 120 + i * 150
        x = 60 + (n[i + 1] % 180)
        bars.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{18 + (n[i] % 14)}" '
            f'rx="9" fill="{accent if i == 1 else "#ffffff"}" opacity="0.18"/>'
        )

    lines = []
    for i in range(8):
        x = 80 + i * 140
        lines.append(f'<line x1="{x}" y1="0" x2="{x - 220}" y2="630" stroke="#ffffff" stroke-opacity="0.05" stroke-width="2"/>')

    safe_title = html.escape(headline or "Trend Setter illustration")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630" role="img">
  <title>{safe_title}</title>
  <rect width="1200" height="630" fill="{bg}"/>
  {''.join(lines)}
  {''.join(balls)}
  {''.join(bars)}
  <rect x="0" y="0" width="1200" height="630" fill="url(#vignette)"/>
  <defs>
    <radialGradient id="vignette" cx="50%" cy="45%" r="75%">
      <stop offset="60%" stop-color="#000000" stop-opacity="0"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0.45"/>
    </radialGradient>
  </defs>
</svg>
"""


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #


def _env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml", "j2"]),
    )


def render_reports(settings: Settings, log, reports_path: Path | None = None) -> Path | None:
    path = reports_path or (sorted(settings.data_dir.glob("reports-*.json"))[-1]
                            if list(settings.data_dir.glob("reports-*.json")) else None)
    if path is None:
        log.error("No reports file found in %s — run routine.write first", settings.data_dir)
        return None
    if not path.exists():
        log.error("Reports file not found: %s", path)
        return None

    payload = json.loads(path.read_text())
    reports = payload.get("reports") or []
    if not reports:
        log.error("Reports file %s has no reports", path)
        return None

    week = payload.get("week") or path.stem.replace("reports-", "")
    week_dir = settings.artifacts_dir / week
    week_dir.mkdir(parents=True, exist_ok=True)

    env = _env()
    css = (TEMPLATES_DIR / "style.css").read_text()
    report_tpl = env.get_template("report.html.j2")
    index_tpl = env.get_template("index.html.j2")

    manifest: list[dict] = []
    used_slugs: set[str] = set()

    for report in reports:
        headline = report.get("headline") or report.get("trend_name") or "Untitled"
        slug = slugify(headline)
        base_slug, i = slug, 2
        while slug in used_slugs:
            slug = f"{base_slug}-{i}"
            i += 1
        used_slugs.add(slug)

        report_dir = week_dir / slug
        report_dir.mkdir(parents=True, exist_ok=True)

        hero_path = report_dir / "hero.svg"
        hero_path.write_text(make_hero_svg(headline))

        sections = [
            {"heading": s.get("heading", ""), "body_html": body_to_html(s.get("body", ""))}
            for s in report.get("sections") or []
        ]
        practical_raw = report.get("practical") or {}
        practical = {
            "heading": practical_raw.get("heading") or "Try it this week",
            "body_html": body_to_html(practical_raw.get("body", "")),
            "steps": practical_raw.get("steps") or [],
            "code": practical_raw.get("code") or "",
            "resource_url": practical_raw.get("resource_url") or "",
        }

        html_out = report_tpl.render(
            headline=headline,
            dek=report.get("dek") or "",
            week=week,
            intro_html=body_to_html(report.get("intro", "")),
            sections=sections,
            practical=practical,
            key_takeaway=report.get("key_takeaway") or "",
            sources=report.get("sources") or [],
            css=css,
            hero_rel="hero.svg",
            hero_alt=f"Abstract illustration for: {headline}",
            reading_minutes=report.get("reading_minutes") or 3,
            word_count=report.get("word_count") or 0,
            confidence=report.get("confidence"),
            generated_at=payload.get("generated_at") or datetime.now(timezone.utc).isoformat(),
        )
        html_path = report_dir / "index.html"
        html_path.write_text(html_out)

        manifest.append({
            "trend_name": report.get("trend_name"),
            "headline": headline,
            "dek": report.get("dek") or "",
            "slug": slug,
            "reading_minutes": report.get("reading_minutes") or 3,
            "html_path": str(html_path.relative_to(ROOT)),
            "hero_path": str(hero_path.relative_to(ROOT)),
            "size_bytes": html_path.stat().st_size + hero_path.stat().st_size,
        })
        log.info("rendered %s -> %s (%d bytes)",
                 headline[:48], html_path.relative_to(ROOT), manifest[-1]["size_bytes"])

    index_path = week_dir / "index.html"
    index_path.write_text(index_tpl.render(
        week=week,
        reports=manifest,
        css=css,
        generated_at=payload.get("generated_at") or datetime.now(timezone.utc).isoformat(),
    ))
    log.info("rendered weekly index -> %s", index_path.relative_to(ROOT))

    out = settings.data_dir / f"rendered-{week}.json"
    out.write_text(json.dumps({
        "week": week,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "index_html": str(index_path.relative_to(ROOT)),
        "reports": manifest,
    }, indent=2, ensure_ascii=False))
    log.info("Wrote manifest %s (%d artifacts)", out, len(manifest))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render reports into HTML artifacts")
    parser.add_argument("--file", type=Path, default=None, help="reports JSON to render")
    args = parser.parse_args(argv)

    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    out = render_reports(settings, log, args.file)
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
