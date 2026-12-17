# Step 1 — Scaffold the Project

Time to lay the foundation, and yes, it's the boring part. But a shaky scaffold is how you end up debugging a cron job at 2 a.m. wondering why nothing works. So let's get the plumbing right the first time.

## What Needs Doing

- **Create the repo layout.** Something sane and boring: a `src/` or `routine/` folder for code, an `artifacts/` folder for generated HTML pages and images, and a `config/` folder for settings. No one ever regretted clear folder names.
- **Install the Hermes library.** Pin it to a specific version in your dependency file so a surprise update doesn't rewrite your routine's personality overnight. Python with a virtualenv or `uv` is the path of least resistance here.
- **Set up your LLM provider keys.** Pick a provider, grab an API key, and store it in `.env` — never, ever hardcoded. Add `.env` to `.gitignore` before you even think about committing.
- **Add a config file.** Put the knobs in one place: the model name, how many trends to report (default 1-3), the target reading time, output paths, and the email recipients. Future-you will be changing these constantly.
- **Build a "hello world" routine.** Write the dumbest possible end-to-end run: Hermes wakes up, calls the LLM with "say hi," and writes the response to a file. If that works, the rest is just adding flesh to the skeleton.
- **Add basic logging.** Timestamped, readable logs from day one. When the weekly run quietly fails in week six, you'll want a trail of breadcrumbs.
- **Write a README stub.** How to install, how to configure, how to run a manual dry run. Three paragraphs is plenty.

## Done When

Running a single command from a clean checkout spins up the routine, hits the LLM, and writes something to disk without exploding.
