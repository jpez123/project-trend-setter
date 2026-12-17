"""Step 6 — the email digest: send the week's artifacts to an inbox.

Builds a plain-text and HTML email: for each rendered report, a headline, a
2-3 sentence tease in the same voice, and an absolute link to the HTML artifact.
Teases are LLM-written with a validation/fallback so the digest never ships empty.

Run without sending (writes previews to data/):
  .venv/bin/python -m routine.email_digest --dry-run

Actually send:
  .venv/bin/python -m routine.email_digest --send
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import smtplib
import sys
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from routine.config import Settings, load_settings
from routine.hermes_client import HermesError, ask
from routine.logging_setup import setup_logging
from routine.write import _style_violations

SENTENCE_RE = re.compile(r"[^.!?]+[.!?]+")
MAX_TEASE_CHARS = 420


# --------------------------------------------------------------------------- #
# links
# --------------------------------------------------------------------------- #


def artifact_url(settings: Settings, week: str, slug: str | None = None) -> str:
    """Absolute URL to an artifact (or the week index when slug is None).
    Falls back to a file:// path when no base URL is configured."""
    base = (settings.artifacts_base_url or "").rstrip("/")
    rel = f"{week}/index.html" if slug is None else f"{week}/{slug}/index.html"
    if base:
        return f"{base}/{rel}"
    local = (Path(__file__).resolve().parent.parent / settings.artifacts_dir / rel)
    return local.resolve().as_uri()


# --------------------------------------------------------------------------- #
# tease generation
# --------------------------------------------------------------------------- #


def _sentence_count(text: str) -> int:
    return len([s for s in SENTENCE_RE.findall(text or "") if s.strip()])


def _fallback_tease(headline: str, dek: str, intro: str) -> str:
    """Cheap fallback: favour the dek, then the first sentence of the intro."""
    parts = []
    if dek.strip():
        parts.append(dek.strip())
    for sentence in SENTENCE_RE.findall(intro or ""):
        s = sentence.strip()
        if s and s not in parts:
            parts.append(s)
        if len(parts) >= 3:
            break
    tease = " ".join(parts[:3]).strip()
    return tease[:MAX_TEASE_CHARS].rsplit(" ", 1)[0]


def build_tease_prompt(report: dict) -> str:
    return f"""Write a 2-3 sentence teaser for this article, in the same blunt,
funny, opinionated voice as the piece itself (think Kotaku, not a newsletter).

Headline: {report.get('headline', '')}
Dek: {report.get('dek', '')}
Intro: {(report.get('intro') or '')[:700]}

Rules:
- Exactly 2 or 3 sentences. Short and punchy.
- Make me want to click: hint at the joke or stakes without giving away the whole
  article or the takeaway.
- No "In this article", no clickbait like "You won't believe", no emoji, no
  hashtags. Avoid these AI-tell phrases: "in today's", "game-changer", "delve",
  "landscape", "leverage", "robust", "seamless", "unlock", "supercharge",
  "revolutionize", "harness", "it's not just", "here's the thing", "the bottom
  line", "in conclusion", "ultimately,".
- Return ONLY the teaser sentences, no quotes, no labels, no markdown."""


def make_tease(report: dict, settings: Settings, log) -> str:
    try:
        reply = ask(build_tease_prompt(report), settings, log, timeout=180).strip().strip('"')
    except HermesError as exc:
        log.warning("tease generation failed (%s); using fallback", exc)
        return _fallback_tease(report.get("headline", ""), report.get("dek", ""),
                               report.get("intro", ""))

    # Validate: 2-3 sentences, sane length, no AI tells.
    if (_sentence_count(reply) < 2 or _sentence_count(reply) > 3
            or len(reply) > MAX_TEASE_CHARS or _style_violations(reply)):
        log.warning("tease failed validation; using fallback")
        return _fallback_tease(report.get("headline", ""), report.get("dek", ""),
                               report.get("intro", ""))
    return reply


# --------------------------------------------------------------------------- #
# rendering the email
# --------------------------------------------------------------------------- #


def build_subject(week: str, count: int) -> str:
    noun = "trend" if count == 1 else "trends"
    return f"Trend Setter: {count} AI {noun} worth your coffee this week"


def build_text(week: str, items: list[dict]) -> str:
    lines = [f"TREND SETTER — week of {week}", ""]
    for it in items:
        lines += [it["headline"].upper(), it["tease"], f"Read it ({it['reading_minutes']} min): {it['url']}", ""]
    lines += [f"Full week index: {items[0]['index_url']}" if items else "", ""]
    lines += ["— Trend Setter", "You get this because you asked a robot to read the internet for you."]
    return "\n".join(lines).strip() + "\n"


EMAIL_CSS = """
body { margin:0; padding:24px 12px; background:#f4f4f7; color:#16161a;
       font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif; }
.wrap { max-width:600px; margin:0 auto; }
.kicker { font-size:12px; font-weight:700; letter-spacing:1.2px; text-transform:uppercase;
          color:#d92b2b; margin:0 0 6px; }
h1.title { margin:0 0 18px; font-size:24px; line-height:1.15; }
.card { background:#ffffff; border:1px solid #e6e6ec; border-radius:12px;
        padding:20px 22px; margin:0 0 16px; }
.card h2 { margin:0 0 8px; font-size:19px; line-height:1.25; }
.card h2 a { color:#16161a; text-decoration:none; }
.card p.tease { margin:0 0 14px; font-size:15px; line-height:1.55; color:#3a3a44; }
.cta { display:inline-block; font-size:14px; font-weight:600; color:#1a4fd6;
       text-decoration:none; }
.meta { font-size:12px; color:#6b6b76; margin-left:8px; }
.footer { font-size:12px; color:#6b6b76; line-height:1.5; margin-top:20px; }
.footer a { color:#1a4fd6; }
"""


def build_html(week: str, items: list[dict]) -> str:
    esc = html_lib.escape
    cards = []
    for it in items:
        cards.append(f"""<div class="card">
  <h2><a href="{esc(it['url'])}">{esc(it['headline'])}</a></h2>
  <p class="tease">{esc(it['tease'])}</p>
  <a class="cta" href="{esc(it['url'])}">Read it →</a><span class="meta">{it['reading_minutes']} min read</span>
</div>""")
    index_url = esc(items[0]["index_url"]) if items else "#"
    cards_html = "\n".join(cards)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(build_subject(week, len(items)))}</title><style>{EMAIL_CSS}</style></head>
<body><div class="wrap">
  <p class="kicker">Trend Setter · week of {esc(week)}</p>
  <h1 class="title">{esc(build_subject(week, len(items)))}</h1>
  {cards_html}
  <p class="footer">Want the whole week at once? <a href="{index_url}">Open the index page</a>.<br>
  You get this because you asked a robot to read the internet for you.</p>
</div></body></html>
"""


# --------------------------------------------------------------------------- #
# sending
# --------------------------------------------------------------------------- #


def send_email(settings: Settings, subject: str, text_body: str, html_body: str, log) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    port = int(os.getenv("SMTP_PORT", "587") or 587)
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()

    if not host or not settings.recipients or not settings.sender:
        raise RuntimeError(
            "SMTP_HOST, EMAIL_RECIPIENTS, and EMAIL_SENDER must be set in .env before sending"
        )

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.sender
    msg["To"] = ", ".join(settings.recipients)
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    log.info("sending digest to %s via %s:%d", ", ".join(settings.recipients), host, port)
    if port == 465:
        # Implicit TLS port — SMTPS, no STARTTLS.
        server_cm = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        server_cm = smtplib.SMTP(host, port, timeout=30)
    with server_cm as server:
        server.ehlo()
        if port != 465:
            server.starttls()
            server.ehlo()
        if user:
            server.login(user, password)
        server.sendmail(settings.sender, settings.recipients, msg.as_string())
    log.info("digest sent")


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #


def _latest_manifest(settings: Settings) -> Path | None:
    files = sorted(settings.data_dir.glob("rendered-*.json"))
    return files[-1] if files else None


STATE_FILE = "email-state.json"


def _load_state(settings: Settings) -> dict:
    path = settings.data_dir / STATE_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _record_sent(settings: Settings, week: str, recipients: list[str]) -> None:
    state = _load_state(settings)
    state[week] = {
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "recipients": recipients,
    }
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / STATE_FILE).write_text(json.dumps(state, indent=2))


def run(settings: Settings, log, manifest_path: Path | None = None,
        send: bool = False, dry_run: bool = False, force: bool = False) -> int:
    path = manifest_path or _latest_manifest(settings)
    if path is None:
        log.error("No rendered manifest in %s — run routine.render first", settings.data_dir)
        return 1
    if not path.exists():
        log.error("Manifest not found: %s", path)
        return 1

    manifest = json.loads(path.read_text())
    week = manifest.get("week") or path.stem.replace("rendered-", "")
    entries = manifest.get("reports") or []
    if not entries:
        log.error("Manifest %s has no rendered reports", path)
        return 1

    if send and not dry_run and not force:
        state = _load_state(settings)
        if week in state:
            log.warning("digest for week %s was already sent at %s — skipping (use --force to resend)",
                        week, state[week].get("sent_at"))
            return 0

    # We need the source reports for teases (intro/dek).
    reports_path = settings.data_dir / f"reports-{week}.json"
    reports_by_name: dict[str, dict] = {}
    if reports_path.exists():
        for r in json.loads(reports_path.read_text()).get("reports", []):
            key = r.get("trend_name") or r.get("headline") or ""
            reports_by_name[key] = r
            reports_by_name[r.get("headline") or ""] = r

    index_url = artifact_url(settings, week)

    items: list[dict] = []
    for entry in entries:
        report = reports_by_name.get(entry.get("trend_name", "")) or reports_by_name.get(entry.get("headline", "")) or {}
        teaser_src = {
            "headline": entry.get("headline") or report.get("headline", ""),
            "dek": entry.get("dek") or report.get("dek", ""),
            "intro": report.get("intro", ""),
        }
        tease = make_tease(teaser_src, settings, log)
        url = artifact_url(settings, week, entry["slug"])
        if not url.startswith(("http://", "https://")):
            log.warning("links are file:// URLs — set email.artifacts_base_url before sending")
        items.append({
            "headline": teaser_src["headline"],
            "tease": tease,
            "url": url,
            "reading_minutes": entry.get("reading_minutes") or 3,
            "index_url": index_url,
        })
        log.info("digest item: %r — %r", teaser_src["headline"][:48], tease[:70])

    subject = build_subject(week, len(items))
    text_body = build_text(week, items)
    html_body = build_html(week, items)

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    out_txt = settings.data_dir / f"email-{week}.txt"
    out_html = settings.data_dir / f"email-{week}.html"
    out_txt.write_text(text_body)
    out_html.write_text(html_body)
    log.info("wrote email previews: %s, %s", out_txt.name, out_html.name)

    if send and not dry_run:
        try:
            send_email(settings, subject, text_body, html_body, log)
        except Exception as exc:  # noqa: BLE001
            log.error("send failed: %s", exc)
            return 1
        _record_sent(settings, week, settings.recipients)
    else:
        log.info("dry run — not sending (pass --send to deliver)")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build (and optionally send) the weekly email digest")
    parser.add_argument("--file", type=Path, default=None, help="rendered manifest JSON")
    parser.add_argument("--dry-run", action="store_true", help="write previews only (default)")
    parser.add_argument("--send", action="store_true", help="actually deliver via SMTP")
    parser.add_argument("--force", action="store_true", help="resend even if already sent this week")
    args = parser.parse_args(argv)

    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    return run(settings, log, args.file, send=args.send, dry_run=args.dry_run, force=args.force)


if __name__ == "__main__":
    sys.exit(main())
