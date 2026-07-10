# Design notes

Why the skill is built the way it is. Useful if you want to contribute or adapt
the approach to another domain.

## Goal

Encode the specific, ORM-dependent, easy-to-forget knowledge about **N+1 queries
and related loading anti-patterns** so that Claude applies it consistently —
during authoring and during review — and produces a *corrected query with the
before → after query count*, not just a warning.

## Why a Skill (and not a prompt or a runtime tool)

- **vs. a one-off prompt:** a skill is discovered automatically from its
  `description` and reused across every session and project. The knowledge lives
  in version control, improves over time, and travels with the team.
- **vs. a runtime detector:** Bullet, nplusone, and django-debug-toolbar are
  excellent but only *flag* what a request actually triggered — you have to
  execute the exact code path first. This skill reads the code statically, across
  ORMs, at authoring/review time, *and writes the fix*. The two are complementary
  — run a detector in dev/CI, use the skill while writing and reviewing.

## Progressive disclosure

Agent Skills reward keeping the always-loaded surface small:

- `SKILL.md` holds the **trigger description**, the **workflow**, the
  **high-frequency risk catalog** (the ~10 patterns that cause most slow
  endpoints), and the **output template**. It's designed to be enough for the
  common case on its own, and it is deliberately ORM-agnostic.
- `reference/*.md` holds the **long tail** — each ORM's loading API, defaults,
  gotchas, and detection tooling. These are pulled in **only when relevant** to
  the stack under review.

This keeps the common path cheap while making deep knowledge available on demand.
Contributors should preserve the split: lean `SKILL.md`, deep `reference/`.

## Severity model

Three levels, because "N+1" isn't the only failure mode:

- 🔴 **N+1** — the query count grows with the number of rows. Must fix.
- 🟡 **Caution** — fine at today's scale but will degrade, *or* a "fix" that
  trades an N+1 for something worse: a cartesian JOIN blowup from eager-loading
  multiple collections, or over-fetching heavy columns. Naming the trade-off is
  the whole value.
- 🟢 **OK** — already eager-loaded, batched, or bounded.

The 🟡 tier matters: eager-loading is not free, and the naive "just add a JOIN"
fix can multiply rows and use *more* resources than the N+1 it replaces.
Collapsing that nuance would train users to apply the wrong fix.

## Output as a runnable fix — measured in queries

Every finding must include a copy-pasteable rewrite **and** the query-count
delta (`51 → 2`). The number is the proof. A review that says "this is an N+1"
without the corrected query and the count just moves the hard part back onto the
user — which is exactly the expertise the skill is supposed to supply.

## Right-sizing

The skill is instructed to recognize bounded/small collections and *not*
prescribe eager-loading for a loop over a handful of config rows. The metric is
whether the query count grows with the data. Over-triggering erodes trust as much
as under-triggering.

## Non-goals

- It is **not** a substitute for load-testing an endpoint against a realistic
  dataset.
- It does **not** connect to your database or profile live traffic; it reasons
  from the code and the context you provide.
- It does **not** replace runtime detectors in CI — run those too.
