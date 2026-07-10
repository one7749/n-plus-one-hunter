# Roadmap

Where `n-plus-one-hunter` is headed. This is a direction, not a contract — timing
depends on contributions and feedback. Have an idea? Open a
[feature request](.github/ISSUE_TEMPLATE/feature_request.yml) or a
[discussion](https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter/discussions).

## ✅ v0.1 — Foundation (shipped)

- Review workflow + a 10-item, ORM-aware risk catalog in `SKILL.md`
- Reference guides: Rails/ActiveRecord, Django, Prisma, SQLAlchemy, and
  ORM-agnostic patterns
- Four worked before/after examples (one per ORM)
- Community scaffolding: contributing guide, code of conduct, issue forms, CI validation

## 🔜 v0.2 — Broader coverage

- [ ] **Sequelize** and **TypeORM** reference guides (Node/TypeScript)
- [ ] **Ecto** reference guide (Elixir — `preload`, the classic N+1 in views)
- [ ] More worked examples: GraphQL resolver fan-out + DataLoader, polymorphic
      associations, N+1 through a serializer library
- [ ] A short "counter caches vs. grouped aggregates" decision guide

## 🧭 v0.3 — Fits into your workflow

- [ ] A **CI recipe**: use the skill to post an N+1 review as a PR comment
- [ ] A companion **GitHub Action** wrapping that recipe
- [ ] Stack auto-detection heuristics (read `Gemfile` / `pyproject.toml` /
      `package.json` / `schema.prisma` for context)
- [ ] Guidance on asserting query counts in tests (`assertNumQueries`,
      `raiseload`, Bullet in CI) so fixes don't regress

## 🔮 Later / ideas

- [ ] Hibernate/JPA (Java) and GORM (Go) notes
- [ ] A curated set of "war story" case studies (a real slow endpoint → the fix)
- [ ] Notes on ORM-level tools that complement the skill (Bullet, nplusone,
      django-debug-toolbar, Prisma logging, SQLAlchemy `raiseload`)

## Non-goals

- Connecting to your database or profiling live traffic — the skill reasons from
  the code and the context you give it.
- Replacing runtime detectors (Bullet, nplusone) — run those in dev/CI *too*.
- Being a substitute for load-testing an endpoint against a realistic dataset.
