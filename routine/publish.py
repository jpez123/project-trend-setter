"""Publish generated artifacts to GitHub Pages via a dedicated gh-pages branch.

Copies everything in artifacts/ to the root of the gh-pages branch, commits,
and pushes. Keeps main clean (artifacts stay gitignored) while giving every
report a stable public URL like:

  https://<user>.github.io/<repo>/<week>/<slug>/index.html

Run:
  .venv/bin/python -m routine.publish --dry-run   # stage locally, don't push
  .venv/bin/python -m routine.publish             # commit + push to origin gh-pages
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from routine.config import Settings, load_settings
from routine.logging_setup import setup_logging

BRANCH = "gh-pages"


def _git(*args: str, cwd: Path, log, check: bool = True) -> subprocess.CompletedProcess:
    log.info("git %s", " ".join(args))
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def _origin_url(root: Path, log) -> str:
    res = _git("remote", "get-url", "origin", cwd=root, log=log)
    return res.stdout.strip()


def publish(settings: Settings, log, push: bool = True) -> str | None:
    root = Path(__file__).resolve().parent.parent
    artifacts_dir = settings.artifacts_dir
    if not artifacts_dir.exists() or not any(artifacts_dir.iterdir()):
        log.error("No artifacts to publish in %s", artifacts_dir)
        return None

    origin = _origin_url(root, log)
    tmp = Path(tempfile.mkdtemp(prefix="trend-setter-pages-"))
    try:
        # Try to fetch an existing gh-pages branch; otherwise start an orphan.
        clone = _git("clone", "--depth", "1", "--branch", BRANCH, origin, str(tmp),
                     cwd=root, log=log, check=False)
        if clone.returncode != 0:
            log.info("no existing %s branch — creating an orphan", BRANCH)
            _git("init", cwd=tmp, log=log)
            _git("checkout", "--orphan", BRANCH, cwd=tmp, log=log)
            _git("remote", "add", "origin", origin, cwd=tmp, log=log)
        _git("config", "user.email", "trendsetter@users.noreply.github.com", cwd=tmp, log=log, check=False)
        _git("config", "user.name", "Trend Setter", cwd=tmp, log=log, check=False)

        # Sync artifacts into the branch root (clean old content except .git).
        for child in tmp.iterdir():
            if child.name == ".git":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        for child in artifacts_dir.iterdir():
            if child.name == ".gitkeep":
                continue
            dest = tmp / child.name
            if child.is_dir():
                shutil.copytree(child, dest)
            else:
                shutil.copy2(child, dest)
        (tmp / ".nojekyll").write_text("")  # bypass Jekyll processing

        # Root landing page: redirect to the newest week's index (weeks sort by date).
        week_dirs = sorted(
            d.name for d in artifacts_dir.iterdir()
            if d.is_dir() and (d / "index.html").exists()
        )
        if week_dirs:
            latest = week_dirs[-1]
            (tmp / "index.html").write_text(
                "<!doctype html>\n<html><head><meta charset=\"utf-8\">\n"
                f"<meta http-equiv=\"refresh\" content=\"0; url={latest}/index.html\">\n"
                f"<title>Trend Setter</title></head>\n"
                f"<body><p>Latest week: <a href=\"{latest}/index.html\">{latest}</a></p></body></html>\n"
            )
            log.info("root index redirects to %s/index.html", latest)

        _git("add", "-A", cwd=tmp, log=log)
        status = _git("status", "--porcelain", cwd=tmp, log=log).stdout.strip()
        if not status:
            log.info("artifacts unchanged — nothing to publish")
            return f"{origin_url_to_pages(origin)}/"
        _git("commit", "-m", "Publish Trend Setter artifacts", cwd=tmp, log=log)

        if push:
            _git("push", "origin", f"{BRANCH}:{BRANCH}", cwd=tmp, log=log)
            log.info("pushed %s to origin", BRANCH)
        else:
            log.info("dry run — not pushing (commit made locally for inspection)")

        url = origin_url_to_pages(origin)
        log.info("GitHub Pages base URL should be: %s", url + "/")
        return url + "/"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def origin_url_to_pages(origin: str) -> str:
    """https://github.com/user/repo.git -> https://user.github.io/repo"""
    cleaned = origin.strip().removesuffix(".git").rstrip("/")
    if cleaned.startswith("git@github.com:"):
        path = cleaned.split("git@github.com:", 1)[1]
    elif "github.com/" in cleaned:
        path = cleaned.split("github.com/", 1)[1]
    else:
        return cleaned
    user, _, repo = path.partition("/")
    return f"https://{user.lower()}.github.io/{repo}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish artifacts to GitHub Pages (gh-pages branch)")
    parser.add_argument("--dry-run", action="store_true", help="prepare locally but don't push")
    args = parser.parse_args(argv)

    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    try:
        url = publish(settings, log, push=not args.dry_run)
    except subprocess.CalledProcessError as exc:
        log.error("git failed: %s", (exc.stderr or exc.stdout or "").strip()[:500])
        return 1
    return 0 if url else 1


if __name__ == "__main__":
    sys.exit(main())
