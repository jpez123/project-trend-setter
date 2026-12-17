# Step 4 — Write the Report Generator

This is the fun part — the part that decides whether people actually read this thing. We're not generating a bulleted list of facts; we're generating something with a voice. Punchy, a little cheeky, the kind of thing that holds your attention for five minutes.

## What Needs Doing

- **Craft the voice prompt.** Give the LLM a clear persona: conversational, opinionated, quick on its feet, contractions welcome. Show it a couple of short examples of the tone you want rather than describing it in adjectives — few-shot beats paragraphs of instruction every time.
- **One report per trend.** Each selected trend gets its own standalone write-up with a headline, an intro hook, a bit of "why this matters to you," and — the important bit — a practical section.
- **Hit the hands-on requirement.** Every report must include a resource or a simple example the reader can actually try. A short code snippet, a setup walkthrough, a link to a demo — something that turns a "huh, neat" into "okay, I'll try that this weekend."
- **Nail the length.** Target two to five minutes of reading time. Have the prompt aim for a rough word count (think 400-1000 words, adjust to taste) and check the resulting length, regenerating if it's miles off. No one signed up for a novel.
- **Structure the output for rendering.** Have the LLM return the report as structured sections — headline, dek/intro, body sections, the practical bit, sources — so the next step can drop it straight into an HTML template without regex surgery.
- **Attach the sources.** Every report keeps its supporting links at the bottom. The reader should be able to verify the claims without doing detective work.
- **Save the drafts.** Write each generated report to a dated JSON or Markdown file. Keep them separate from the final HTML so you can regenerate the page without re-running the LLM and burning tokens.

## Done When

Given a trend's title and sources, the generator spits out a structured, voice-y report that's the right length, includes a real hands-on takeaway, and reads like something you'd actually finish on purpose.
