"""Hero illustrations for reports.

Primary mode: ask the LLM for a flat-vector SVG scene that depicts the
article's actual subject (a fuel gauge + receipt for a token-budget piece,
etc.). Sanitized and validated before we ever write it to disk.

Fallback mode: the old deterministic abstract SVG, used if generation fails
or the config sets hero_mode = "abstract".

No API keys beyond the LLM, no network, no external images.
"""

from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET

from routine.config import Settings
from routine.hermes_client import HermesError, ask

MAX_SVG_BYTES = 60_000
MAX_ELEMENTS = 300

# Only these tags are allowed inside a hero SVG.
ALLOWED_TAGS = {
    "svg", "defs", "lineargradient", "radialgradient", "stop", "g", "rect",
    "circle", "ellipse", "line", "polyline", "polygon", "path", "title",
    "tspan", "clippath", "mask", "desc",
}
FORBIDDEN_TAGS = {"script", "foreignObject", "image", "iframe", "a", "style"}

PALETTES = [
    ("#14141b", "#2b6cb0", "#7c3aed", "#f6ad55"),
    ("#101820", "#0f766e", "#0284c7", "#fbbf24"),
    ("#1a1420", "#9d174d", "#7c3aed", "#38bdf8"),
    ("#0f172a", "#1d4ed8", "#0ea5e9", "#f472b6"),
    ("#18181b", "#b91c1c", "#f97316", "#fde68a"),
    ("#111827", "#065f46", "#10b981", "#a7f3d0"),
]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def build_prompt(report: dict) -> str:
    headline = report.get("headline") or report.get("trend_name") or ""
    dek = report.get("dek") or ""
    intro = (report.get("intro") or "")[:700]
    thesis = report.get("thesis") or ""
    practical = (report.get("practical") or {}).get("body") or ""
    return f"""Create a flat-vector editorial hero illustration as SVG for this tech article.

Headline: {headline}
Dek: {dek}
Thesis: {thesis}
Intro: {intro}
Practical bit: {practical[:400]}

Design brief:
- viewBox="0 0 1200 630" width="1200" height="630" xmlns="http://www.w3.org/2000/svg".
- Depict the article's CONCRETE subject with 2-5 recognizable objects so a reader
  sees what it's about at a glance. Turn the core metaphor into physical things
  (a meter/gauge for budgets, a leaking pipe or envelope for data leaks, a gate
  with a checklist for code review, a conveyor belt for pipelines).
- Flat geometric style: solid fills + at most two gradients. Simple shapes only
  (rect, circle, ellipse, line, polygon, polyline, path with few commands).
  Dark background, 3-4 accent colors, good contrast. Objects spread across the
  full 1200x630 canvas with clear silhouettes; avoid tiny unreadable clutter.
- NO text or lettering at all. NO scripts, NO external URLs, NO <image>, NO
  <foreignObject>, NO filters, NO embedded CSS.
- Keep the file under 40KB and roughly 20-90 elements.

Return ONLY the raw SVG markup, starting with <svg and ending with </svg>.
No markdown fences, no commentary."""


def _strip_fences(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:xml|svg|html)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("<svg")
    end = cleaned.rfind("</svg>")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no <svg> block in response")
    return cleaned[start:end + len("</svg>")]


def validate_svg(svg: str) -> str:
    """Enforce well-formed, script-free, self-contained SVG."""
    if len(svg.encode()) > MAX_SVG_BYTES:
        raise ValueError(f"svg too big ({len(svg.encode())} bytes)")

    root = ET.fromstring(svg)  # raises on malformed XML
    if _local(root.tag) != "svg":
        raise ValueError("root element is not <svg>")
    if root.attrib.get("viewBox") != "0 0 1200 630":
        raise ValueError("viewBox must be '0 0 1200 630'")

    count = 0
    for el in root.iter():
        count += 1
        name = _local(el.tag)
        if name in FORBIDDEN_TAGS:
            raise ValueError(f"forbidden tag <{name}>")
        if name not in ALLOWED_TAGS:
            raise ValueError(f"unexpected tag <{name}>")
        for attr, value in el.attrib.items():
            a = _local(attr)
            if a.startswith("on"):
                raise ValueError(f"event handler attribute {a}")
            if isinstance(value, str) and ("javascript:" in value.lower()
                                           or "url(http" in value.lower()
                                           or "data:" in value.lower()):
                raise ValueError(f"unsafe attribute value in {a}")
            if a == "href" and not value.startswith("#"):
                raise ValueError("external href not allowed")
        if count > MAX_ELEMENTS:
            raise ValueError(f"too many elements ({count})")
    return svg


def generate_illustration(report: dict, settings: Settings, log) -> str:
    """Ask the LLM for a topical SVG; validate strictly. Raises on failure."""
    reply = ask(build_prompt(report), settings, log, timeout=300)
    svg = _strip_fences(reply)
    return validate_svg(svg)


def make_abstract_svg(headline: str) -> str:
    """Fallback: deterministic geometric art seeded by the headline."""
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


def build_hero(report: dict, settings: Settings, log, force: bool = False) -> tuple[str, str]:
    """Return (svg_text, mode) — mode is 'illustration' or 'abstract'."""
    headline = report.get("headline") or report.get("trend_name") or ""
    if settings.hero_mode == "abstract":
        return make_abstract_svg(headline), "abstract"
    try:
        svg = generate_illustration(report, settings, log)
        return svg, "illustration"
    except (HermesError, ValueError, ET.ParseError) as exc:
        log.warning("hero illustration failed (%s) — falling back to abstract art", exc)
        return make_abstract_svg(headline), "abstract"
