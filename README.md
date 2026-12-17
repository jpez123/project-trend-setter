# Trend Setter

Weekly AI trend reports for fullstack engineers — researched, written, styled, and emailed by a Hermes-powered routine. See `documentation/PROJECT.md` for the plan, `documentation/STEP-*.md` for the details.

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .          # add the Hermes dependency in pyproject.toml first
```

Copy the env template and fill in your keys:

```bash
cp .env.example .env
```

## Configure

Everything tunable lives in `config/settings.toml` — provider, model, trend count, reading time, paths, email recipients. Secrets stay in `.env`.

## Run a smoke test

```bash
python -m routine.hello_world
```

Logs land in `logs/`, output lands in `artifacts/`. If Hermes isn't installed yet the command tells you so and exits non-zero.

## Layout

```
documentation/   plan + per-step details
routine/         the routine code (starts here)
config/          settings.toml
artifacts/       generated HTML reports + images (gitignored)
data/            raw research output + run state (gitignored)
logs/            dated log files (gitignored)
```
