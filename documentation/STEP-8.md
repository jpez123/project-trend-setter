# Step 8 — Test, Tune, and Ship

Everything's wired up. Now comes the part that separates "it runs" from "it's actually good." Do a few full dry runs, read the output with a critical eye, and knock the rough edges off until you'd genuinely look forward to this landing in your inbox.

## What Needs Doing

- **Dry-run a full cycle.** Run the whole pipeline end-to-end with a test config — real research, but send the email to yourself and maybe skip anything that costs you money unnecessarily. Watch where it's slow and where it breaks.
- **Read the reports like a reader.** Are they actually engaging, or did the LLM slip into LinkedIn-influencer voice? Do the jokes land? Is the two-to-five-minute target on point? Adjust the voice prompt and examples until the output sounds right, not just correct.
- **Audit the images.** Do they make sense next to the content? Are they too big or too small? Are any of them just awkward? Swap the image strategy if generated art keeps looking stiff — a clean screenshot often beats a mushy AI illustration.
- **Verify every link.** Click through the email, then every source link and artifact link. Broken links are the fastest way to make the whole thing feel sloppy.
- **Check the picking quality.** Look back at a few weeks' worth of selections — did it surface genuinely useful stuff, or did it fall for hype? Tune weights and prompt instructions, and consider your source list — maybe one source is pure noise and should go.
- **Watch the costs.** Token usage adds up over a month of weekly runs. Note roughly what each run costs and trim the prompts if it's painful. The routine should be cheap enough to run indefinitely without flinching.
- **Write real docs.** Update the README with how to launch a manual run, how to preview artifacts, how to change recipients, and how to troubleshoot the common failures. Boring, but it's the difference between a project and a pile of code.
- **Turn it on for real.** Flip the switch on the scheduler, ship the first genuine weekly digest, and then — this is the key part — tweak it as you go. It's your digest; make it one you actually want to read.

## Done When

The routine runs on its own every week, the reports read like something you'd choose to read, nothing's broken, and you've stopped thinking about it because it just works.
