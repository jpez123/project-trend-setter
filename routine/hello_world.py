"""Step 1 smoke test: Hermes wakes up, says hi, writes it to disk.

Run with: .venv/bin/python -m routine.hello_world

Note: `hermes-agent` is a CLI-first package — there is no `import hermes`.
We invoke the `hermes` executable that lives beside this virtualenv's python.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from routine.config import load_settings
from routine.logging_setup import setup_logging


def find_hermes() -> str | None:
    """Prefer the venv-local `hermes` binary, fall back to PATH."""
    candidate = Path(sys.executable).parent / "hermes"
    if candidate.exists():
        return str(candidate)
    return shutil.which("hermes")


def main() -> int:
    settings = load_settings()
    log = setup_logging(settings.logs_dir)
    log.info("Trend Setter hello-world starting")
    log.info("Config: provider=%s model=%s trends=%d-%d read=%dmin",
             settings.provider, settings.model, settings.min_trends,
             settings.max_trends, settings.target_read_minutes)

    hermes_bin = find_hermes()
    if not hermes_bin:
        log.error(
            "Hermes CLI not found. Install it into the venv first:\n"
            "  .venv/bin/pip install hermes-agent==0.19.0"
        )
        return 1
    log.info("Hermes CLI: %s", hermes_bin)

    try:
        version_out = subprocess.run(
            [hermes_bin, "--version"],
            capture_output=True, text=True, timeout=60, check=True,
        ).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        log.error("Hermes CLI failed to run: %s", exc)
        return 1
    log.info("Hermes version: %s", version_out.splitlines()[0] if version_out else "unknown")

    # Real one-shot agent call — Hermes is CLI-first, so we shell out.
    prompt = "Reply with exactly: Hello from Hermes."
    cmd = [
        hermes_bin, "-z", prompt,
        "--provider", settings.provider,
        "-m", settings.model,
    ]
    log.info("Calling Hermes: %s -z <prompt> --provider %s -m %s",
             hermes_bin, settings.provider, settings.model)
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=180,
        )
    except subprocess.TimeoutExpired:
        log.error("Hermes call timed out after 180s")
        return 1
    reply = (result.stdout or "").strip()
    if result.returncode != 0:
        log.error("Hermes exited %d: %s", result.returncode,
                  (result.stderr or reply).strip()[:500])
        return 1
    if not reply:
        log.error("Hermes returned an empty response")
        return 1
    log.info("Hermes replied: %s", reply.splitlines()[0][:200])

    out_dir = settings.artifacts_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_path = out_dir / f"hello-{stamp}.txt"
    out_path.write_text(
        f"Hello from Trend Setter — {datetime.now(timezone.utc).isoformat()}\n"
        f"provider={settings.provider} model={settings.model}\n"
        f"hermes={hermes_bin}\n"
        f"reply={reply}\n"
    )
    log.info("Wrote %s", out_path)
    log.info("Hello-world complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
