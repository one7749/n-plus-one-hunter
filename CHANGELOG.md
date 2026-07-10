# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] — 2026-07-10

### Added

- Initial release of the **n-plus-one-hunter** Claude Agent Skill.
- `SKILL.md` with a 10-item, ORM-aware risk catalog (classic N+1, nested N+1,
  count/exists-in-a-loop, cartesian eager-load blowups, over-fetching, missing
  FK indexes, pagination × N+1, duplicate queries), a review workflow, and an
  output template that reports the query-count before/after.
- Reference guides for ActiveRecord/Rails, the Django ORM, Prisma, SQLAlchemy,
  and ORM-agnostic patterns (preload-vs-join, DataLoader, counter caches,
  indexing, and when an N+1 is acceptable).
- Four worked before/after examples — one per ORM — that double as a test corpus.
- Professional README: hero demo, problem→solution→result narrative, worked
  scenarios, a "why a skill vs. a plain prompt" positioning section, and a
  comparison to runtime detectors (Bullet, nplusone).
- Hand-built SVG hero (`assets/hero.svg`) that renders on GitHub with no external
  assets, plus a demo-recording plan in `assets/README.md`.
- Community scaffolding: contribution guide, code of conduct, GitHub Issue Forms
  (bug / pattern / feature) + PR template, `ROADMAP.md`, `SECURITY.md`, and a CI
  workflow that validates the skill structure.

[Unreleased]: https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter/releases/tag/v0.1.0
