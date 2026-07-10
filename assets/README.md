# Assets & demo strategy

## What ships today

- **`hero.svg`** — the README hero. A hand-built terminal mockup that renders
  instantly on GitHub (no recording, no external hosting) and tells the whole
  problem→fix story in one glance: an N+1 loop, the review, and the `51 → 2`
  query-count payoff. This is deliberately the *first* thing a visitor sees,
  because the value has to land in under 10 seconds.
- **`social-preview.svg`** — the editable source for the social card (the image
  shown when the repo is linked on X, Slack, LinkedIn). See the note below on
  exporting the PNG that GitHub actually wants.

That means the repo looks complete right now. Everything below is an **upgrade
path**, not a blocker.

## The upgrade: a real demo GIF

A short screen capture of the skill working is the single biggest driver of
stars once the repo starts getting traffic. When you're ready, record it and
either swap the hero `<img src="assets/hero.svg">` for `assets/demo.gif`, or add
it just below the hero.

### Demo script (aim for 15–25 seconds)

The demo must show a **real, painful problem getting solved fast**. Keep it tight:

1. **(2s)** Open Claude Code in a repo with a slow endpoint. Screen is calm.
2. **(3s)** Type a natural request:
   *"Why is `PostsController#index` making so many queries?"*
3. **(6s)** The review renders: the 🔴 **N+1** finding, the one-line reason
   (*"1 + N — one query per post for `author`; ~51 on this page"*).
4. **(8s)** The **fix** appears — `Post.includes(:author)` and the counter-cache —
   ending on the punchline **`51 queries → 2`**. **End on this frame.** The payoff
   is the number.

Rules that make demos convert:
- Show a *real* before/after — the honesty is the selling point.
- End on the solution and the query-count number, not the problem.
- No dead air; cut typing pauses.
- Redact real hostnames/credentials.

### Tooling

- **Windows:** [ScreenToGif](https://www.screentogif.com/) (free, excellent)
- **macOS:** [Kap](https://getkap.co/)
- **Linux:** [Peek](https://github.com/phw/peek)
- **Terminal-only:** [asciinema](https://asciinema.org/) → export to GIF/SVG
  with [`agg`](https://github.com/asciinema/agg)

Keep it under ~3–5 MB so it loads fast. Use a theme with good contrast in both
GitHub light and dark mode.

## Social preview image

GitHub lets you set a **social preview** (Settings → General → Social preview) —
the card shown when the repo is linked on X, Slack, LinkedIn, etc. It wants a
**1280×640 PNG**.

The editable source is included here as `social-preview.svg`. Export it to
`social-preview.png` at 1280×640 before uploading — for example:

```bash
# any one of these:
rsvg-convert -w 1280 -h 640 social-preview.svg -o social-preview.png
inkscape social-preview.svg --export-width=1280 --export-filename=social-preview.png
# or open it in the browser and screenshot at 1280×640
```

Then upload the PNG at **Settings → General → Social preview**.
