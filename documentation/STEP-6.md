# Step 6 — Build the Email Digest

The reports exist, but nobody's going to go hunting for a folder of HTML files. The email is the front door — the thing that actually lands in your inbox every week and tells you what's worth your time before you click.

## What Needs Doing

- **Compose the digest.** For each trend, the email carries a title and a juicy two-to-three-sentence tease — the kind that makes you click — plus a link straight to the corresponding artifact. Nothing more. Keep it scannable.
- **Generate the teases.** Either derive them from the report's intro or have the LLM write them in the same voice. Two or three sentences, conversational, no spoilers. The email should feel like a friend saying "hey, you need to see this."
- **Build plain and HTML versions.** A simple HTML email for the pretty version, plus a plain-text fallback for the people (and clients) who prefer it. Both need working links — test them, don't just trust the template.
- **Wire up delivery.** SMTP with an app password works fine for a personal project; a transactional service like Resend or SendGrid is the next step up if you want better deliverability and logs. Keep all credentials in `.env`.
- **Use absolute links.** Email clients are finicky about relative paths. Make sure each artifact link is a full, clickable URL — that means the HTML pages need to be hosted somewhere reachable, even if it's just a static folder on a cheap host or object storage.
- **Handle multiple recipients.** Keep the recipient list in config. This is a personal digest for now, but no reason to hardcode a single address.
- **Send a manual test.** Trigger a real send to yourself, open it in two different mail clients, click every link. If a link 404s or the layout implodes in Gmail, you'll want to know now and not on Sunday night.

## Done When

One command builds a tidy email digest with titles, teasers, and working absolute links, and delivers it to your inbox without landing in spam.
