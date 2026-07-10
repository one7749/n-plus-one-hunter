# ORM-agnostic patterns

The concepts behind every N+1 fix, independent of framework. Read this for the
*why*; read the per-ORM reference for the exact API. When you understand these
five ideas, the ORM-specific method names are just spelling.

## What an N+1 actually is

You load a list of parents with one query. Then, for each parent, you touch an
association — and because associations are **lazy by default in most ORMs**, each
touch fires its own query. One query becomes `1 + N`.

```
SELECT * FROM posts LIMIT 50;            -- 1 query: the parents
-- then, per post, triggered by post.author:
SELECT * FROM authors WHERE id = 1;      -- +1
SELECT * FROM authors WHERE id = 2;      -- +1
... 48 more ...                          -- 51 queries to render one page
```

The tell: **the query count grows with the number of rows.** Double the data,
double the queries. That is the entire failure mode, and every pattern below is a
variation on it.

### Why it slips through

- **Tests seed 3 rows.** `1 + 3` is invisible; `1 + 5000` is an outage.
- **The loop is hidden.** It's rarely a literal `for`. It's a serializer run once
  per row, a view partial rendered per item, or a GraphQL resolver called per
  parent. The iteration is framework-driven, so there's no `each` to notice.
- **Each query is fast.** 0.5 ms × 500 = 250 ms of pure round-trips, plus
  connection-pool contention under concurrency. Individually cheap, collectively
  fatal.

## The one fix, five shapes

Every remedy is "**move the work out of the loop and do it in a bounded number of
queries.**" That takes five concrete shapes:

### 1. Eager-load the association at the boundary

Declare, on the query that loads the parents, every association the loop will
touch. The ORM then fetches them in **one additional query** (a `WHERE fk IN
(...)`) or a JOIN, instead of one per row.

| ORM | Eager-load |
|-----|-----------|
| ActiveRecord | `Post.includes(:author)` |
| Django | `Post.objects.select_related("author")` |
| Prisma | `prisma.post.findMany({ include: { author: true } })` |
| SQLAlchemy | `select(Post).options(joinedload(Post.author))` |

Result: `1 + N → 2` (or `1` with a JOIN).

### 2. Preload vs. join — and the cartesian trap

There are two ways to eager-load, and picking the wrong one for collections is
its own incident:

- **Join strategy** — one query with a `LEFT OUTER JOIN`. Perfect for a
  **to-one** association (`belongs_to` / `ForeignKey`): no row multiplication.
- **Separate-query preload** — a second query, `WHERE fk IN (parent_ids)`,
  stitched in memory. Correct for **to-many** collections (`has_many`).

Why it matters: joining **two or more collections** multiplies rows. Eager-load a
post's 20 comments *and* its 15 tags with a single JOIN and the database returns
`20 × 15 = 300` rows for that one post — a **cartesian product** the app must then
de-duplicate in memory. This is the classic "I fixed the N+1 and now it's slower"
regression.

Rule of thumb: **to-one → join; to-many (especially more than one) → separate
preload.** Each ORM exposes both; see its reference for which method is which
(`preload` vs `eager_load`, `select_related` vs `prefetch_related`, `joinedload`
vs `selectinload`, `relationLoadStrategy`).

### 3. Push aggregates into the database

`parent.children.count` inside a loop is an N+1 of `COUNT` queries — often *worse*
than fetching rows. Never count by iterating in application code. Two fixes:

- **Grouped aggregate** — one query: `SELECT parent_id, COUNT(*) FROM children
  GROUP BY parent_id`, joined back to the parents (`annotate(Count(...))`,
  `left_joins.group.count`, `_count`, `func.count().group_by()`).
- **Counter cache** — store `children_count` as a column on the parent, updated
  on insert/delete. Reads become free (it's already selected with the parent).
  Best when the count is read far more often than the collection changes.

The same applies to `sum`, `max`, and existence (`exists?` / `EXISTS`): compute
it in SQL over the whole set, not per row.

### 4. Fetch only what you render

N+1's quieter cousin is **over-fetching**:

- `SELECT *` that drags heavy `TEXT` / `JSON` / `BLOB` columns you don't display.
- Eager-loading an association the view never actually uses (you "fixed" a
  non-problem and added a query).

Select narrowly (`select` / `only` / `pluck` / `values` / `load_only`). Fetch the
columns and associations you render — no more.

### 5. Index the foreign keys your loads use

Even the perfect two-query rewrite runs `SELECT * FROM children WHERE parent_id
IN (...)`. Without an index on `parent_id`, that's a sequential scan every time.
**Index the foreign keys** your eager-loads and filters touch. (Some ORMs index
FKs automatically — Django does; ActiveRecord does *not* for plain integer
columns — check the reference.)

## Detection

You do not have to guess. Make the queries visible:

- **Count queries in a test.** The most durable guard: assert the query count for
  an endpoint and it can never silently regress.
  - Django: `assertNumQueries(2)`
  - Rails: the Bullet gem, or assert on `ActiveSupport::Notifications`
  - SQLAlchemy: an event listener on `before_cursor_execute`, or `raiseload`
  - Prisma: a `$on('query')` counter
- **Fail loudly on lazy loads.** `strict_loading` (Rails 6.1+) and `raiseload`
  (SQLAlchemy) turn an accidental lazy load into a raised exception instead of a
  silent query — so an N+1 breaks the test suite rather than production.
- **Watch the log in development.** Bullet (Rails), `nplusone` +
  django-debug-toolbar (Django), Prisma query logging, SQLAlchemy `echo=True`.
  These only catch what a request actually executes — pair them with static
  review (this skill) which catches code paths you didn't happen to exercise.

## The DataLoader pattern (GraphQL and batched services)

In GraphQL, a field resolver runs **once per parent object**, so `Post.author`
resolving with a per-post fetch is an N+1 by construction — and eager-loading at
the top is awkward because you don't know which fields the query asked for.

The standard fix is **[DataLoader](https://github.com/graphql/dataloader)**:
instead of fetching immediately, each resolver *registers* the key it needs
(`authorId`); DataLoader collects all keys requested in the same tick, issues one
batched query (`WHERE id IN (...)`), and hands each resolver its result. `N`
per-row fetches collapse to **one batched query per level**, and a per-request
cache deduplicates repeats. Use a **fresh DataLoader per request** (never a global
one) so its cache can't leak data between users.

## When an N+1 is fine

Not every `1 + N` is a bug. Right-size the advice:

- **Bounded N.** A loop over a fixed, small set (the 5 statuses in an enum, a
  dozen config rows) is `1 + 12` forever — not worth a refactor.
- **N is genuinely 1.** A detail page that loads one record and its one author has
  no loop to hoist.
- **The per-row work is irreducibly per-row.** If each iteration calls a distinct
  external API or does work that truly can't be set-based, batching the DB part is
  all you can do.

The question is always the same: **does the query count grow with the data?** If
yes, fix it. If no, leave it — over-flagging trains people to ignore the tool.
