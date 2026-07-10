# Contributing to n-plus-one-hunter

Thank you for helping developers ship faster endpoints. ORMs are deep and their
loading APIs differ in subtle ways, so **corrections and additions are the most
valuable thing you can contribute** — a single accurate fix can save someone a
production slowdown.

## Ways to contribute

- **Fix a pattern.** If any fix is wrong, doesn't actually reduce the query
  count, or introduces a new problem (a cartesian JOIN, over-fetching), correct
  it. Cite the ORM's docs in your PR.
- **Add a pattern.** A query anti-pattern we don't cover yet (polymorphic N+1,
  N+1 through a cache, GraphQL resolver fan-out, …).
- **Add ORM coverage.** Sequelize, TypeORM, Ecto, Objection, Hibernate, GORM, etc.
- **Add framework notes.** How eager-loading is expressed idiomatically in a
  framework we haven't documented well.
- **Add a worked example.** A new `slow.<ext>` / `fast.<ext>` pair under
  `examples/`.
- **Improve the docs.** Clarity, typos, better explanations.

## Project layout

```
SKILL.md              # entry point: trigger description, workflow, risk catalog, output template
reference/            # on-demand deep knowledge (loaded only when relevant)
  rails.md            # ActiveRecord — includes / preload / eager_load, counter caches, Bullet
  django.md           # Django ORM — select_related / prefetch_related, annotate, nplusone
  prisma.md           # Prisma — include / select, relationLoadStrategy, DataLoader
  sqlalchemy.md       # SQLAlchemy — joinedload / selectinload, raiseload
  patterns.md         # ORM-agnostic: what N+1 is, detection, preload-vs-join, indexing
examples/             # before/after pairs that also serve as a test corpus
```

Keep `SKILL.md` lean — it's loaded often, so only the high-frequency catalog and
the workflow live there. Push ORM depth into `reference/`. This "progressive
disclosure" split is deliberate; please preserve it.

## Standards for a pattern change

A good pattern PR states:

1. **What loops**, and **which association or aggregate** it touches.
2. **How the query count grows** with the data (`1 + N`, `1 + N·M`, …).
3. **A runnable fix** — copy-pasteable code in the ORM's idiom, with the
   **before → after query count**.
4. **ORM/version conditions** — defaults and API names differ; note them.
5. **A source** — link the ORM's official docs.

Accuracy over completeness. A precise fix for one ORM beats a vague one for all
of them.

## Adding an example

1. Create `examples/NN-short-name/` with a `slow.<ext>` and a `fast.<ext>`
   (`.rb`, `.py`, `.ts`, … — match the ORM).
2. Comment both files: the `slow` one should explain *why* the query count grows;
   the `fast` one should explain the fix and state the before → after count.
3. Add a row to the table in `examples/README.md`.

The CI check requires that any folder with a `slow.*` also has a matching
`fast.*`.

## Testing your change by hand

There's no build step. To sanity-check, install the skill locally (see the
README), then ask Claude to review the relevant `slow.<ext>` and confirm it
produces guidance equivalent to your `fast.<ext>`.

## Pull request process

1. Fork and create a branch: `git checkout -b add-sequelize-reference`.
2. Make the change; keep it focused (one logical change per PR).
3. Update `CHANGELOG.md` under `## [Unreleased]`.
4. Open the PR using the template; describe the pattern and cite your source.

By contributing you agree your work is licensed under the project's
[MIT License](LICENSE).

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md). By
participating you're expected to uphold it.
