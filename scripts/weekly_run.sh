#!/usr/bin/env bash
# Weekly Trend Setter pipeline entry point (called by launchd or by hand).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p logs
exec "$ROOT/.venv/bin/python" -m routine.run "$@"
