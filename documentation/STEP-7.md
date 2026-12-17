# Step 7 — Schedule the Weekly Run

The routine works when you poke it. Cool. Now let's make it work without you. The whole promise is "once a week, it just shows up," and that means putting it on a schedule and making sure it remembers what it's done.

## What Needs Doing

- **Chain the pipeline into one command.** Research → pick → write → render → email, all behind a single entry point. One command, full cycle. This is what the scheduler will call.
- **Pick a schedule.** A weekly cron job is the classic move — say Sunday evening or Monday morning, whenever you actually want to read it. A GitHub Action or a hosted scheduler works too if you don't want to keep a machine awake. Pick a time and stick to it.
- **Persist state.** Keep the "already reported" list and the run history somewhere durable — a small JSON or SQLite file in persistent storage. The scheduler should be able to skip duplicates week after week.
- **Host the artifacts.** Make sure the generated HTML pages and images end up somewhere with a stable public URL so the email links keep working. Object storage with a CDN, GitHub Pages, whatever's simplest.
- **Handle the messy weeks.** Sources that fail, an LLM that returns garbage, a trend week that's just thin — the routine should log it, degrade gracefully, and still leave a trail. A failed week should never silently vanish.
- **Add a run summary.** After each run, log what got picked, what got emailed, and whether anything broke. One glanceable file per week is enough. If a week looks empty, you'll know immediately why.
- **Guard against double sends.** A simple lock or "already sent this week" check so a retry doesn't spam your inbox with the same digest three times.

## Done When

You can leave the project alone for a month, come back, and find four tidy weekly digests in your inbox, four sets of artifacts at stable URLs, and a clean log explaining exactly what happened each week.
