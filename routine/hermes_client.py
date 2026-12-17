"""Thin wrapper around the Hermes CLI one-shot call.

Hermes is CLI-first (there is no `import hermes`), so everything in the
pipeline that needs the model shells out to the venv-local `hermes` binary.
We restrict the toolset to `todo` — the model can plan, but it cannot touch
the shell, filesystem, or web on its own. Our Python code owns side effects.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from routine.config import Settings

DEFAULT_TIMEOUT = 300


def find_hermes() -> str | None:
    """Prefer the venv-local `hermes` binary, fall back to PATH."""
    candidate = Path(sys.executable).parent / "hermes"
    if candidate.exists():
        return str(candidate)
    return shutil.which("hermes")


class HermesError(RuntimeError):
    """Raised when the Hermes CLI call fails or returns nothing."""


def ask(prompt: str, settings: Settings, log, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Run a one-shot prompt through Hermes and return the reply text."""
    hermes_bin = find_hermes()
    if not hermes_bin:
        raise HermesError(
            "Hermes CLI not found. Install it into the venv:\n"
            "  .venv/bin/pip install hermes-agent==0.19.0"
        )

    cmd = [
        hermes_bin, "-z", prompt,
        "--provider", settings.provider,
        "-m", settings.model,
        "-t", settings.hermes_toolsets,
    ]
    log.info("hermes one-shot: provider=%s model=%s toolsets=%s prompt_chars=%d",
             settings.provider, settings.model, settings.hermes_toolsets, len(prompt))

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise HermesError(f"Hermes call timed out after {timeout}s") from exc

    reply = (result.stdout or "").strip()
    if result.returncode != 0:
        detail = (result.stderr or reply).strip()[:500]
        raise HermesError(f"Hermes exited {result.returncode}: {detail}")
    if not reply:
        raise HermesError("Hermes returned an empty response")
    return reply
