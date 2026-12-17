"""Step 7 — the weekly pipeline: research -> pick -> write -> render -> publish -> email.

One command, full cycle, with:
- a file lock so a manual run and a scheduled run can't overlap,
- per-step timing and error capture,
- a glanceable run summary per week (data/runs-<week>.json),
- a weekly email guard so a retry can't double-send.

Run:
  .venv/bin/python -m routine.run              # full live run
  .venv/bin/python -m routine.run --dry-run    # no push, no email
"""

from __future__ import annotations

import argparse
import fcntl
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from routine import email_digest, pick, publish, render, research, write
from routine.config import Settings, load_settings
from routine.logging_setup import setup_logging

LOCK_FILE = "run.lock"
RUNS_DIR = "runs"


class PipelineError(Exception):
    pass


def _week_for_runs(settings: Settings) -> str:
    """Week id = date of latest candidates file if present, else today (UTC)."""
    files = sorted(settings.data_dir.glob("candidates-*.json"))
    if files:
        return files[-1].stem.replace("candidates-", "")
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _update_run_summary(settings: Settings, week: str, attempt: dict) -> Path:
    runs_dir = settings.data_dir / RUNS_DIR
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / f"run-{week}.json"
    if path.exists():
        try:
            existing = json.loads(path.read_text())
        except Exception:  # noqa: BLE001
            existing = {"week": week, "attempts": []}
    else:
        existing = {"week": week, "attempts": []}
    existing["attempts"].append(attempt)
    existing["last_updated"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(existing, indent=2, ensure_ascii=False))
    return path


def run(settings: Settings, log, dry_run: bool = False, force_email: bool = False,
        skip_publish: bool = False) -> int:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    lock_path = settings.data_dir / LOCK_FILE

    with lock_path.open("w") as lock_handle:
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log.warning("another run is already in progress — exiting")
            return 0

        started = datetime.now(timezone.utc)
        steps: list[dict] = []

        def step(name: str, fn):
            t0 = time.monotonic()
            log.info("=== step: %s ===", name)
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001
                elapsed = round(time.monotonic() - t0, 2)
                log.error("step %s failed after %.1fs: %s", name, elapsed, exc)
                steps.append({"step": name, "ok": False, "seconds": elapsed, "error": str(exc)[:500]})
                raise PipelineError(f"{name} failed: {exc}") from exc
            elapsed = round(time.monotonic() - t0, 2)
            ok = result is not None and result is not False and result != 1
            steps.append({"step": name, "ok": ok, "seconds": elapsed})
            log.info("=== step %s done in %.1fs (%s) ===", name, elapsed, "ok" if ok else "no output")
            return result

        status = "ok"
        error_text = ""
        try:
            candidates_path = step("research", lambda: research.run(settings, log))
            if candidates_path is None:
                raise PipelineError("research produced no candidates")

            trends_path = step("pick", lambda: pick.run(settings, log))
            if trends_path is None:
                raise PipelineError("pick produced no trends")

            reports_path = step("write", lambda: write.run(settings, log))
            if reports_path is None:
                raise PipelineError("write produced no reports")

            manifest_path = step("render", lambda: render.render_reports(settings, log))
            if manifest_path is None:
                raise PipelineError("render produced no manifest")

            if skip_publish:
                log.info("skipping publish (--skip-publish)")
            else:
                url = step("publish", lambda: publish.publish(settings, log, push=not dry_run))
                if url is None:
                    log.warning("publish returned nothing — artifacts may not be live")

            code = step("email", lambda: email_digest.run(
                settings, log, manifest_path, send=not dry_run,
                dry_run=dry_run, force=force_email,
            ))
            if code != 0:
                raise PipelineError(f"email step exited {code}")

        except PipelineError as exc:
            status = "failed"
            error_text = str(exc)
        except Exception as exc:  # noqa: BLE001
            status = "failed"
            error_text = f"unexpected: {exc}"
            log.error("unexpected failure: %s", exc)

        week = _week_for_runs(settings)
        attempt = {
            "started_at": started.isoformat(),
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "dry_run": dry_run,
            "steps": steps,
            "error": error_text,
        }
        summary_path = _update_run_summary(settings, week, attempt)
        log.info("run summary -> %s (status=%s)", summary_path.relative_to(settings.data_dir.parent), status)
        if status != "ok":
            log.error("weekly run failed: %s", error_text)
            return 1
        log.info("weekly run complete — all steps green")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the full weekly Trend Setter pipeline")
    parser.add_argument("--dry-run", action="store_true",
                        help="do everything except publishing to Pages and sending email")
    parser.add_argument("--force-email", action="store_true",
                        help="send the digest even if this week was already emailed")
    parser.add_argument("--skip-publish", action="store_true", help="skip the gh-pages push")
    args = parser.parse_args(argv)

    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    return run(settings, log, dry_run=args.dry_run, force_email=args.force_email,
               skip_publish=args.skip_publish)


if __name__ == "__main__":
    sys.exit(main())
