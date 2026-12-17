# Trend Setter — Project Plan

## Project Summary

So here's the deal: the AI world sprints ahead every week, and keeping up with it is basically a second job you didn't ask for. Trend Setter fixes that by handing the whole chore over to a routine built on the Hermes library. Once a week, it goes out, pokes around the web, and comes back with the one to three trends that actually matter to a fullstack engineer — the AI tools and workflows you should probably know about before everyone else in the standup meeting does.

But this isn't a boring link dump. Each trend gets its own write-up, dressed up like something you'd actually want to read — punchy, opinionated, a little irreverent, the kind of thing that makes a five-minute read feel like two. Every entry clocks in around two to five minutes, tosses in an image or two so your eyeballs don't glaze over, and — here's the good part — gives you a resource or a dead-simple example so you can go hands-on instead of just nodding along.

Then, because nobody wants to dig through a folder of files, the routine wraps it up nicely. You get an email with a title and a juicy two-to-three-sentence tease for each trend, plus links straight to the full artifact — a tidy HTML page where the whole show lives. Think of it as your weekly briefing on the stuff that's about to be everywhere, minus the doomscrolling.

## Tech Stack

- **Hermes library** — the engine behind the routine. It handles the crawling, the reasoning, and the writing, so we're orchestrating smarts instead of babysitting scripts.
- **Web research layers** — search and fetch tooling so Hermes can sweep the internet for AI tools, workflows, and whatever the community is losing its mind over this week.
- **LLM provider** — the brains for trend selection and for writing the reports in that snappy, article-style voice.
- **HTML templating** — turns each report into a standalone, readable page with layout, headings, and images baked in.
- **Image generation or sourcing** — gives every entry its visual hook, whether that's generated art or a well-picked screenshot.
- **Email delivery** — SMTP or a transactional email service (think Resend or SendGrid) that sends the weekly digest with titles, teasers, and artifact links.
- **Scheduler** — a weekly cron job or hosted scheduler that kicks the whole routine off without anyone lifting a finger.
- **Storage** — a lightweight folder or object store to hold generated HTML artifacts and image assets, and to keep track of what's already been reported.

## Implementation Steps

1. **Scaffold the project.** Set up the repo, install the Hermes library, wire up your LLM credentials, and get a "hello world" routine running end-to-end. Boring, sure, but future-you will thank you.

2. **Build the research pass.** Have the routine sweep the web — AI news, dev communities, release notes, tool announcements — and collect candidate topics with sources. Broad net first, no judgment yet.

3. **Add the trend picker.** Now make it opinionated. Rank the candidates and pick the top one to three trends that genuinely matter to a fullstack developer, with a bias toward tools and workflows you can actually try.

4. **Write the report generator.** Prompt the LLM for each trend in that Kotaku-ish voice: punchy, engaging, readable in two to five minutes. Include a practical resource or a simple hands-on example for every single entry. No trend ships without homework.

5. **Make it pretty.** Generate or source images per entry, then render everything through an HTML template into a standalone page with clean typography, sections, and images. Test the reading time so nobody's stuck reading a novel.

6. **Build the email digest.** Compose a message with each trend's title, a two-to-three-sentence tease, and a link to the corresponding artifact. Fire it off via SMTP or a transactional email service.

7. **Schedule the weekly run.** Hook the routine into a cron job or hosted scheduler so it runs every week, stores artifacts to disk or object storage, and remembers what it already covered to avoid repeats.

8. **Test, tune, and ship.** Dry-run a full cycle, check the voice and image quality, confirm links work in the email, and adjust the prompts until the reports feel like something you'd actually read on purpose. Then let it run.
