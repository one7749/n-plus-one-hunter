<div align="center">

# 🔍 n-plus-one-hunter

### That list endpoint fires one query per row. This finds it before it hits production.

**A [Claude](https://claude.com/claude-code) Agent Skill that finds N+1 queries and related ORM anti-patterns in your code — then rewrites them with the right eager-load and shows the query count drop.**

[![Claude Agent Skill](https://img.shields.io/badge/Claude-Agent%20Skill-8A63D2?logo=anthropic&logoColor=white)](#-install-in-30-seconds)
[![Validate](https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter/actions/workflows/validate.yml/badge.svg)](https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter/actions/workflows/validate.yml)
[![Ship-Safe family](https://img.shields.io/badge/Ship--Safe-family-1f2328)](https://github.com/windchillscalanthes-ship-it/ship-safe-skills)
[![License: MIT](https://img.shields.io/badge/License-MIT-3fb950.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-58a6ff.svg)](CONTRIBUTING.md)
[![ORMs](https://img.shields.io/badge/Rails%20·%20Django%20·%20Prisma%20·%20SQLAlchemy-supported-336791)](reference/)

<br/>

<img src="assets/hero.svg" alt="n-plus-one-hunter finding an N+1 query and rewriting it — 51 queries down to 2" width="820">

<br/>

<sub><i>Rails / ActiveRecord · Django · Prisma · SQLAlchemy · Sequelize · TypeORM · Ecto · GraphQL resolvers</i></sub>

</div>

---

## The 10-second version

You write an endpoint that lists 50 posts, each showing its author. It looks
fine. Tests pass — they seed three rows. You merge it. In production it runs
**51 queries** where 2 would do, and when the list grows to 5,000 rows the page
takes four seconds and the database starts queuing.

**`n-plus-one-hunter` reads the code, tells you exactly what loops and how many
queries it costs, and hands you the eager-loaded rewrite — before it ever reaches
`main`.** It installs in 30 seconds and triggers automatically when you touch a
controller, serializer, resolver, or query. No config, no dependencies.

```diff
- posts = Post.all
- posts.each { |post| puts post.author.name }   # 🔴 1 + N — one query per post for author (51 total)
+ posts = Post.includes(:author)                # ✅ eager-load at the boundary
+ posts.each { |post| puts post.author.name }   # ✅ 2 queries total, regardless of row count
```

---

## The problem

Every one of these looks innocent. Every one runs a query per row:

| You wrote | What actually happens |
|-----------|----------------------|
| `posts.each { \|p\| p.author.name }` | `1 + N` — one query per post for its author |
| `order.items.count` inside a loop | `1 + N` **aggregate** queries, one `COUNT` per order |
| A serializer that reads `user.profile` | `1 + N`, hidden — the loop is the serializer itself |
| `post.comments.each { \|c\| c.author }` | `1 + N + N·M` — a nested N+1 that explodes |
| "Fixed" it with a JOIN across two `has_many` | A cartesian product — *more* rows than you started with |

The rules that make these fast are real and ORM-specific: `preload` vs
`eager_load` in Rails, `select_related` vs `prefetch_related` in Django,
`include` vs `select` and `relationLoadStrategy` in Prisma, `selectinload` vs
`joinedload` in SQLAlchemy. Pick the wrong one and you trade an N+1 for a
row-explosion. Most developers re-derive this every time — or learn it when an
endpoint falls over.

## The solution

`n-plus-one-hunter` encodes that hard-won expertise into Claude so the review
happens **automatically, consistently, every time** — and produces a fix, not just
a warning:

- 🔎 **Detects** every query that grows with the data — a 10-item catalog: classic
  N+1, nested N+1, count/exists-in-a-loop, cartesian eager-load blowups,
  over-fetching, missing FK indexes, pagination × N+1.
- 🧠 **Explains** the exact cost: `1 + N`, `1 + N·M`, with the number on a real page.
- 🔧 **Rewrites** it with the *correct* strategy — preload vs. join — in your ORM's
  idiom, not a generic "add a JOIN."
- 📉 **Proves it** — every fix states the query-count drop (`51 → 2`).
- 🎯 **Right-sizes** the advice — a loop over 12 config rows doesn't get a refactor.

## The result

You ship list endpoints that stay flat as the data grows — 2 queries whether the
page has 5 rows or 5,000. No mystery slowdowns, no 3am "why is the database at
100%" page for an endpoint that "worked."

---

## 🤔 Why not just ask Claude yourself?

The single most important question — and the reason a skill beats an ad-hoc prompt:

| | Plain prompt | **n-plus-one-hunter skill** |
|---|:---:|:---:|
| Triggers automatically on every list endpoint / serializer / resolver | ❌ only when you remember | ✅ always |
| Carries the ORM-specific strategy rules (preload vs eager_load, `select_related` vs `prefetch_related`, `selectinload` vs `joinedload`, `relationLoadStrategy`) | ⚠️ reconstructed from memory, easy to get wrong | ✅ curated & pinned |
| Knows the *cartesian-blowup* trap of the naive JOIN fix | ⚠️ sometimes | ✅ always warns |
| Same review for your whole team | ❌ everyone prompts differently | ✅ commit it, everyone gets it |
| Reports the query-count before/after | ⚠️ sometimes | ✅ every time |

A prompt is only as good as what you remember to type. A skill is the reviewer
that never forgets the difference between `preload` and `eager_load`.

---

## 🚀 Install in 30 seconds

The skill is just a folder with a `SKILL.md`. Drop it where Claude looks for
skills — no build, no dependencies.

**For every project (your machine):**

```bash
git clone https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter.git \
  ~/.claude/skills/n-plus-one-hunter
```

**For one project (commit it so your whole team gets it):**

```bash
git clone https://github.com/windchillscalanthes-ship-it/n-plus-one-hunter.git \
  .claude/skills/n-plus-one-hunter
```

> **Windows:** use `%USERPROFILE%\.claude\skills\n-plus-one-hunter` or `.claude\skills\n-plus-one-hunter`.

That's it. Claude discovers the skill from its description and loads it
automatically when you're working on data-loading code. Confirm with `/skills` or
just ask *"what skills do you have?"*

---

## Usage

You don't invoke it by name — it triggers on intent. Just work on your code and
ask naturally:

> "Why is `PostsController#index` making so many queries?"
>
> "Is this an N+1?"
>
> "Review this serializer before I merge it."
>
> "How do I eager-load comments and their authors here?"

Best used as a **pre-merge gate**: paste the controller/serializer/resolver, get
the N+1s and the rewrite before it hits `main`.

### Realistic scenarios

<details>
<summary><b>① The list endpoint that got slow</b></summary>

> **You:** `/dashboard` takes 3 seconds now. Here's the controller.
>
> **Skill:** 🔴 `1 + N` — `@orders` loads in one query, then the view reads
> `order.customer.name` per row (one query each) and `order.items.count` per row
> (one `COUNT` each). On 200 orders that's ~401 queries. Fix:
> ```ruby
> @orders = Order.includes(:customer)          # eager-load the belongs_to
>                .left_joins(:items).group(:id)  # count in one grouped query
>                .select("orders.*, COUNT(items.id) AS items_count")
> ```
> **Result:** ~401 → 2.

</details>

<details>
<summary><b>② The JOIN "fix" that made it slower</b></summary>

> **You:** I added `.includes(:comments, :tags)` but memory usage exploded.
>
> **Skill:** 🟡 Eager-loading **two `has_many`** with a single JOIN returns a
> cartesian product — `comments × tags` rows per post. Force separate-query
> preloading instead so each collection is its own `IN (...)` query:
> ```ruby
> Post.preload(:comments, :tags)   # two extra queries, no row multiplication
> ```

</details>

<details>
<summary><b>③ The GraphQL resolver fan-out</b></summary>

> **You:** My `Post.author` resolver hits the DB for every post in the list.
>
> **Skill:** 🔴 A field resolver runs once per parent — that's an N+1 by
> construction. Batch it with DataLoader so all author ids in a tick collapse to
> one `WHERE id IN (...)`:
> ```ts
> const authorLoader = new DataLoader(ids =>
>   prisma.user.findMany({ where: { id: { in: ids } } })
>     .then(rows => ids.map(id => rows.find(r => r.id === id))));
> ```

</details>

See [`examples/`](examples/) for four fully worked before/after pairs — one per ORM.

---

## What it catches

<div align="center">

| Pattern | Cost | Fix |
|---------|------|-----|
| Classic N+1 (belongs_to per row) | `1 + N` | Eager-load at the boundary |
| N+1 in a serializer / template / API | `1 + N` | Eager-load at the feeding query |
| Nested N+1 (assoc-of-assoc) | `1 + N + N·M` | Nested eager-load |
| Count / aggregate per row | `1 + N` | Counter cache or grouped `COUNT` |
| `exists?` / lookup per row | `1 + N` | Preload a set, check in memory |
| Cartesian blowup (JOIN of 2+ has_many) | `N·M·…` rows | Separate-query preload |
| Over-fetching columns | wasted IO | `select` / `pluck` / `only` |
| Missing FK index | seq scan | Index the eager-load's foreign key |
| Pagination × N+1 | per page, forever | Same eager-load fixes |
| Duplicate identical queries | wasted round-trips | Memoize / query cache |

</div>

ORM-specific APIs, defaults, and detection tooling live in [`reference/`](reference/).

## Supported stacks

- **ORMs (deep references):** Rails / ActiveRecord · Django · Prisma · SQLAlchemy
- **Also reasons about:** Sequelize · TypeORM · Ecto · GraphQL resolvers (DataLoader)
- **Detection tools it knows:** Bullet (Rails) · nplusone + django-debug-toolbar
  (Django) · Prisma query logging · SQLAlchemy `raiseload` / `echo`

## How it works

`n-plus-one-hunter` uses **progressive disclosure** — the core idea behind Agent
Skills:

- `SKILL.md` carries the trigger, the review workflow, and the high-frequency risk
  catalog (small, cheap to load, ORM-agnostic).
- [`reference/`](reference/) holds the deep, ORM-specific detail — pulled in **only
  when relevant** to the stack in front of you.

```
n-plus-one-hunter/
├── SKILL.md          # workflow + risk catalog + output format
├── reference/        # loaded on demand: rails, django, prisma, sqlalchemy, patterns
└── examples/         # worked before/after pairs, one per ORM
```

## How it compares to runtime detectors

Tools like [Bullet](https://github.com/flyerhzm/bullet) (Rails),
[nplusone](https://github.com/jmcarp/nplusone) (Django/Python), and
[django-debug-toolbar](https://django-debug-toolbar.readthedocs.io/) are excellent
and prove the demand — but they only flag what a request **actually executed**, so
you have to run the exact code path first. `n-plus-one-hunter` is **complementary**:
it reads the code statically, across ORMs, at authoring/review time, **explains the
cost**, and **writes the corrected query**. Run a detector in dev/CI *and* this
skill while you author and review.

## Roadmap

See [ROADMAP.md](ROADMAP.md). Highlights: Sequelize/TypeORM/Ecto references, a CI
PR-review recipe, a companion GitHub Action, and more worked examples (GraphQL
fan-out, polymorphic N+1). Ideas and PRs welcome.

## Contributing

ORMs are deep and their loading APIs differ in subtle ways — **corrections and new
patterns are the most valuable contribution you can make.** A single accurate fix
can save someone a production slowdown. Start with [CONTRIBUTING.md](CONTRIBUTING.md)
and the [issue templates](.github/ISSUE_TEMPLATE).

## Disclaimer

Treat the output as an expert-informed **review, not a guarantee**. Query cost
depends on your exact ORM version, data distribution, indexes, and access
patterns. Always verify against a realistic dataset — assert the query count in a
test so fixes don't regress.

## License

[MIT](LICENSE) © 2026 [windchillscalanthes-ship-it](https://github.com/windchillscalanthes-ship-it)

<div align="center">
<br/>
<strong>If this flattened one of your endpoints, a ⭐ helps other developers find it before their next slow-page incident.</strong>

<sub>Part of the <b>Ship-Safe</b> family of pre-merge review skills · see also <a href="https://github.com/windchillscalanthes-ship-it/safe-migrations">safe-migrations</a></sub>
</div>
