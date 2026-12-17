# Step 5 — Make It Pretty

Great writing in an ugly page is still a rough experience. This step is about making the artifact look like something a person would *choose* to open — clean type, decent spacing, and an image or two so the eyes have somewhere to land.

## What Needs Doing

- **Build the HTML template.** One clean page per trend (or one page per week with sections — pick whichever reads better, though one page per trend keeps the "artifact" idea tidy). Big readable headline, comfortable body text, sensible max-width, and a footer with sources and the date.
- **Style it without a mountain of CSS.** A small, hand-tuned stylesheet is plenty. Nice typography, generous line-height, and a light/dark-friendly palette will carry you a long way without pulling in a framework.
- **Sort out the images.** For each trend, generate an illustration or pick a relevant, licensed screenshot. One hero image per report is the sweet spot. Keep the file sizes reasonable so pages don't crawl, and store images alongside the HTML so links don't rot.
- **Add image alt text.** Non-negotiable for accessibility, and it's also an easy win for anyone scraping the page later.
- **Render and link.** Wire the report generator's structured output into the template, then run a pass that turns every draft into a finished HTML file. Give each artifact a predictable, dated filename and stable path.
- **Make it self-contained-ish.** Inline the CSS (or keep it right next to the file) and use relative image paths so each artifact travels as a neat little package.
- **Check the reading experience.** Open a finished artifact on a phone and a laptop. If it hurts to read, it's not done. Also verify the em-dashes and code snippets survive the template unscathed.

## Done When

Every trend draft becomes a good-looking, self-contained HTML page with a hero image, readable typography, intact sources, and a stable URL/path you can link to from anywhere.
