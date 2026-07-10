## What does this change?

<!-- A short description. One logical change per PR, please. -->

## Type

- [ ] Fix an incorrect/unhelpful piece of advice
- [ ] Add a new query anti-pattern
- [ ] Add ORM coverage (Sequelize, TypeORM, Ecto, …)
- [ ] Add/improve ORM reference notes
- [ ] Add a worked example
- [ ] Docs / typo

## For pattern changes, confirm:

- [ ] States **what loops** and **how the query count grows** with the data
- [ ] Includes a **runnable fix** with the **before → after query count**
- [ ] Notes any **ORM/version conditions** (defaults and API names differ)
- [ ] **Cites a source** (link to the ORM's official docs): <!-- link -->

## Checklist

- [ ] Kept `SKILL.md` lean; pushed ORM depth into `reference/`
- [ ] Updated `CHANGELOG.md` under `## [Unreleased]`
- [ ] Verified locally by asking Claude to review the relevant `slow.*` example
