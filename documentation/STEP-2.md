# Step 2 — Build the Research Pass

Now the routine actually goes outside. This is the fishing trip: cast a wide net, haul in a pile of maybe-relevant stuff, and let the next step do the judging. Resist the urge to curate here — that's not this step's job.

## What Needs Doing

- **Line up your sources.** Think AI/dev news sites, release notes, tool announcement pages, dev communities like Hacker News or Reddit, and a handful of newsletters or blogs that stay on top of AI tooling. Keep the list in a config file so you can tweak it without touching code.
- **Wire up search and fetch.** Use Hermes' web tooling (or a search API) to pull candidate items from those sources each week. Grab the title, URL, source, publish date, and a short snippet for every candidate.
- **Filter by recency.** The whole point is *weekly* relevance. Drop anything older than the window — a 10-day-old release note is ancient history in AI time.
- **Normalize and dedupe.** Same story from four outlets? Collapse it into one candidate with the best source attached. Nobody needs to read about the same launch four times.
- **Stash raw results.** Save the week's raw candidates to a dated JSON file in `artifacts/` or a `data/` folder. It's cheap insurance, makes debugging sane, and means you can re-run the later steps without hammering the web again.
- **Add a manual override.** A flag or config entry to inject a URL or topic by hand. Sometimes you spot a trend yourself and want to force it through the pipeline — let yourself do that.
- **Handle the failure modes.** Rate limits, timeouts, a source that's down — catch them, log them, and keep going. A weekly routine that dies because one blog returned a 500 is a sad routine.

## Done When

One command pulls the week's candidate topics, drops the stale duplicates, and leaves you with a tidy, dated JSON file worth feeding into the next step.
