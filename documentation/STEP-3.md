# Step 3 — Add the Trend Picker

Here's where the routine grows opinions. Anyone can aggregate links; the value is in saying "of this week's noise, *these* one to three things actually matter." This step is all judgment, and it lives in a good prompt plus a light scoring pass.

## What Needs Doing

- **Write the ranking prompt.** Feed the LLM the candidate pool and ask it to pick the top one to three trends that a fullstack software engineer should genuinely know about. Bias hard toward things that are *practical* — AI tools and workflows you can try, not just abstract hype.
- **Score and explain.** Have it return a structure, not a paragraph: trend title, a short rationale, a confidence score, and the supporting sources. Structured output means no fragile parsing later.
- **Enforce the "practical" bar.** Add an explicit instruction that any trend must come with a resource or a simple example someone can actually implement. If a candidate trend is all sizzle and no hands-on, it's out.
- **Cap the count.** Hard limit of three, minimum of one. If it's a slow week, one solid trend beats three padded ones. Also add a similarity check so it doesn't pick three flavors of the same story.
- **Remember what you've covered.** Keep a running list of previously reported trends in a small state file. Have the prompt skip anything already covered recently so your inbox doesn't repeat itself.
- **Save the picks.** Write the selected trends — with their rationales and sources — to a dated JSON file alongside the raw candidates. That file is the handoff to the report generator.
- **Sanity-check the output.** Validate the structure, and if the LLM returns something malformed or empty, retry once, then fall back to a clear, logged error. Silent nonsense is worse than a loud failure.

## Done When

You can point the picker at a week of candidates and reliably get back one to three well-justified, non-duplicate, practical trends in a clean structure.
