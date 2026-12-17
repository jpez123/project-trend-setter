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

MAX_SVG_BYTES = 80_000
MAX_ELEMENTS = 400

# Drawing tags we keep. Everything else gets pruned by the sanitizer, with
# text-like tags dropped so the model can't ship garbled lettering.
ALLOWED_TAGS = {
    "svg", "defs", "lineargradient", "radialgradient", "stop", "g", "rect",
    "circle", "ellipse", "line", "polyline", "polygon", "path", "title",
    "desc", "clippath", "mask", "pattern", "symbol", "marker", "use",
    "lineargradient", "radialgradient",
}
DRAWING_TAGS = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path"}
FORBIDDEN_TAGS = {
    "script", "foreignobject", "image", "iframe", "a", "style", "text",
    "tspan", "textpath", "animate", "set", "filter", "switch", "audio",
    "video", "canvas", "form", "input", "button",
}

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
- Depict this specific article's story like a magazine illustration — a real
  scene with 3-6 recognizable objects, not abstract blobs. Turn the headline into
  pictures: if it says "AI found 146 Firefox bugs", draw a fox, bugs/beetles with
  a magnifying glass, a triage board with sticky notes, a counter. If it names a
  product, tool, animal, or job title, draw that thing recognizably.
- Use literal nouns from the headline and intro first, then one visual metaphor
  for the argument (a conveyor belt jammed with bugs, a meter, a leaking pipe).
- Style: flat editorial vector, bold silhouettes, solid fills plus at most two
  gradients, 4-5 accent colors on a dark background, generous contrast, clear
  foreground/background layering. Keep shapes readable at 720px wide. Avoid
  crowded tiny detail; a few big confident shapes beat fifty small ones.
- NO text or lettering (no <text>). NO scripts, NO external URLs, NO <image>,
  NO <foreignObject>, NO <filter>, NO <style>. Use only: svg, defs, g, rect,
  circle, ellipse, line, polyline, polygon, path, use, gradients.
- Keep the file under 50KB and roughly 20-120 elements.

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


def sanitize_svg(svg: str) -> str:
    """Prune unsafe/disallowed bits instead of rejecting a good illustration.

    Drops forbidden tags (script, text, image, filter, style, ...), unknown
    tags, event handlers, external hrefs and CSS, then checks the result still
    looks like a real drawing. Raises ValueError only if nothing usable is left.
    """
    if len(svg.encode()) > MAX_SVG_BYTES * 2:
        raise ValueError(f"svg far too big ({len(svg.encode())} bytes)")

    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg)  # raises on malformed XML
    if _local(root.tag) != "svg":
        raise ValueError("root element is not <svg>")

    def _unsafe_value(value: str) -> bool:
        v = value.lower()
        return any(bad in v for bad in ("javascript:", "data:", "url(http", "http://", "https://"))

    def _clean(el: ET.Element) -> None:
        for child in list(el):
            name = _local(child.tag)
            if name in FORBIDDEN_TAGS or name not in ALLOWED_TAGS:
                el.remove(child)
                continue
            _clean(child)

    def _strip_attrs(el: ET.Element) -> None:
        for attr in list(el.attrib):
            a = _local(attr)
            value = el.attrib[attr]
            if a.startswith("on") or a == "style":
                del el.attrib[attr]
            elif a == "href" and not str(value).startswith("#"):
                del el.attrib[attr]
            elif isinstance(value, str) and _unsafe_value(value):
                del el.attrib[attr]

    _clean(root)
    for el in root.iter():
        _strip_attrs(el)

    if not root.attrib.get("viewBox"):
        root.attrib["viewBox"] = "0 0 1200 630"
    root.attrib.pop("width", None)
    root.attrib.pop("height", None)
    if not root.attrib.get("preserveAspectRatio"):
        root.attrib["preserveAspectRatio"] = "xMidYMid slice"

    drawing = [el for el in root.iter() if _local(el.tag) in DRAWING_TAGS]
    if len(drawing) < 5:
        raise ValueError(f"svg has only {len(drawing)} drawing elements — not a real illustration")
    total = sum(1 for _ in root.iter())
    if total > MAX_ELEMENTS:
        raise ValueError(f"too many elements ({total})")

    out = ET.tostring(root, encoding="unicode")
    if len(out.encode()) > MAX_SVG_BYTES:
        raise ValueError(f"svg too big ({len(out.encode())} bytes)")
    return out


def validate_svg(svg: str) -> str:
    """Backwards-compatible name: sanitize and return."""
    return sanitize_svg(svg)


def generate_illustration(report: dict, settings: Settings, log,
                          feedback: str | None = None) -> str:
    """Ask the LLM for a topical SVG; sanitize strictly. Raises on failure."""
    prompt = build_prompt(report)
    if feedback:
        prompt += f"\n\nYour previous SVG was rejected: {feedback}. Fix that and try again."
    reply = ask(prompt, settings, log, timeout=300)
    svg = _strip_fences(reply)
    return sanitize_svg(svg)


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
    feedback: str | None = None
    for attempt in (1, 2):
        try:
            svg = generate_illustration(report, settings, log, feedback=feedback)
            log.info("hero illustration %r: attempt %d ok (%d bytes)", headline[:40], attempt, len(svg))
            return svg, "illustration"
        except (HermesError, ValueError, ET.ParseError) as exc:
            log.warning("hero illustration attempt %d for %r failed: %s",
                        attempt, headline[:40], exc)
            feedback = str(exc)
    log.warning("hero illustration failed twice for %r — falling back to abstract art", headline[:40])
    return make_abstract_svg(headline), "abstract"
