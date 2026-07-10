---
name: n-plus-one-hunter
description: >-
  Find and fix N+1 queries and related ORM query anti-patterns — the loop that
  quietly fires one database query per row. Reviews application code for N+1s,
  nested N+1s, count/exists-in-a-loop, cartesian eager-load blowups, over-fetching,
  and missing foreign-key indexes, then rewrites them with the correct eager-load
  strategy and shows the query-count before/after. Use whenever writing or
  reviewing code that loads a collection and touches an association, a serializer
  or API response, a GraphQL resolver, a view template, or a background job — in
  ActiveRecord/Rails, the Django ORM, Prisma, SQLAlchemy, Sequelize, TypeORM,
  Ecto, or raw query code — and especially before merging an endpoint that renders
  a list.
license: MIT
---

# N+1 Query Hunter

Catch the loop that silently fires one database query per row — and turn it into
a constant number of queries before it reaches production.

A single innocent-looking line inside a loop (`post.author.name`,
`order.items.count`, `user.profile.avatar`) issues a fresh query on every
iteration. Render 50 posts and you've run 51 queries where 2 would do. It passes
review, passes tests (which seed 3 rows), and then the endpoint that lists 500
rows takes four seconds and melts the database under load. This skill reviews the
code, explains exactly *what* loops and *how many* queries it costs as a function
of N, and produces the eager-loaded rewrite.

## When to use this

- You are **writing** code that loads a collection and reads an association.
- You are **reviewing** a controller, serializer, resolver, view, or job in a diff.
- An endpoint or page got **slow**, or a background job is hammering the database.
- Someone asks "why is this making so many queries?", "is this an N+1?", or
  "how do I eager-load this?".

If the collection is small and bounded (a handful of config rows, a fixed-size
lookup), an N+1 may be harmless — say so and don't over-engineer. The metric is
whether the query count **grows with the data**.

## Workflow

1. **Establish context.** Identify the **ORM** and **framework** (and version if
   you can — eager-load APIs and defaults differ), and the **entry point**: a
   controller action, serializer, GraphQL resolver, view template, or job. That
   tells you where the collection is loaded and where associations are touched.

2. **Find the loops.** Locate every iteration over a collection that came from a
   query — `each` / `map` / `for` / list comprehension / `.map()` / `Enum.map` —
   and list every **association access** or **aggregate** performed inside it.
   Associations are also touched *outside* explicit loops: in serializers, view
   partials rendered per row, and resolvers invoked per parent. Treat those as
   loops too.

3. **Trace the query boundary.** Find where the parent collection is loaded. Ask:
   is the association the loop touches **eager-loaded at that boundary**? If not,
   each access is a separate round-trip.

4. **Classify each access** against the catalog below and assign a severity.
   Estimate the query count as a function of N (and nested M):
   - 🔴 **N+1** — the query count **grows with the number of rows**. Must fix.
   - 🟡 **Caution** — fine at today's scale but will degrade, or a "fix" that
     trades N+1 for a worse problem (a cartesian JOIN blowup, over-fetching).
     Name the condition.
   - 🟢 **OK** — already eager-loaded, batched, or bounded. No change needed.

5. **Rewrite the 🔴/🟡s.** For each, give:
   - the concrete cost (`1 + N`, `1 + N + N·M`, etc.) with the count on a
     realistic page,
   - a **runnable rewrite** — the correct eager-load (**preload vs. joined**),
     counter cache, grouped aggregate, column selection, or batch — in the
     project's ORM idiom, and
   - the **query-count result** (`51 → 2`). Always show the number.

6. **Report** using the output template at the end. Lead with the 🔴s.

For ORM-specific APIs, defaults, and detection tooling, load the reference file
for the stack in front of you rather than guessing:

- `reference/rails.md` — ActiveRecord: `includes` / `preload` / `eager_load` /
  `joins`, counter caches, `strict_loading`, the Bullet gem.
- `reference/django.md` — Django ORM: `select_related` / `prefetch_related`,
  `Prefetch` objects, `annotate`/`Count`, `only`/`defer`, the `nplusone` package.
- `reference/prisma.md` — Prisma: `include` / `select`, `relationLoadStrategy`,
  fluent API pitfalls, DataLoader for GraphQL.
- `reference/sqlalchemy.md` — SQLAlchemy: `joinedload` / `selectinload` /
  `subqueryload`, lazy strategies, `raiseload` to catch N+1s.
- `reference/patterns.md` — ORM-agnostic: what N+1 is, how to detect it, preload
  vs. join trade-offs, DataLoader, counter caches, indexing, and when N+1 is fine.

Read the reference for the ORM in front of you rather than guessing framework-
specific behavior (the strategy names and defaults genuinely differ).

## Risk catalog (the high-frequency offenders)

"Boundary" = where the parent collection is loaded. "N" = number of parent rows;
"M" = rows in a nested association. Query counts assume lazy associations (the
default in every ORM here unless you eager-load).

| # | Pattern | Why it's expensive | Fix |
|---|---------|--------------------|-----|
| 1 | **Classic N+1** — loop a collection, read a `belongs_to`/`has_one` per row (`post.author.name`) | `1 + N`: one query for the parents, then one per row for the association. | Eager-load the association at the boundary: `includes`/`select_related`/`include`/`joinedload`. |
| 2 | **N+1 in a serializer / template / API response** — the loop is hidden in the view or serializer, not an explicit `each` | Same `1 + N`, harder to see because the iteration is framework-driven (one partial/serializer per row). | Eager-load at the query that feeds the serializer; declare the needed associations there. |
| 3 | **Nested N+1 (N+1²)** — association-of-an-association in a nested loop (`post.comments.each { c.author }`) | `1 + N + N·M`: explodes multiplicatively. | Nested eager-load: `includes(comments: :author)` / `prefetch_related` / `include: { comments: { include: { author } } }` / nested `selectinload`. |
| 4 | **Count / aggregate per row** — `parent.children.count` (or `.size`, `sum`, `exists?`) inside the loop | `1 + N` **aggregate** queries — often worse than a row fetch. | Counter cache, or a single grouped aggregate (`GROUP BY`) / `annotate(Count(...))` joined back to the parents. |
| 5 | **`exists?` / lookup per row** — membership or existence check per element | `1 + N` queries just to answer yes/no. | Preload the related ids once into a set and check in memory; or a single `WHERE ... IN`. |
| 6 | **Over-fetching via joined eager-load — cartesian blowup** — eager-loading **two or more `has_many`** with a single JOIN | Rows multiply (`N·M·…`); the DB ships and the app materializes a cartesian product. This is the trap when "fixing" an N+1 with a JOIN. | Use **separate-query preloading** (`preload` / `prefetch_related` / `selectinload`) for collections instead of one big JOIN. |
| 7 | **Over-fetching columns** — `SELECT *` (or eager-loading associations you never render), including heavy `TEXT`/`JSON`/`BLOB` columns | Wasted IO, memory, and network per row; N+1's quieter cousin. | Select only the columns you render (`select`/`only`/`pluck`/`defer`); don't eager-load unused associations. |
| 7b | **`includes` that silently stays lazy** — Rails: referencing the association in a *string* SQL condition without `references`, so it never actually eager-loads | You think you fixed the N+1; you didn't. | Use `references(:assoc)` with `includes`, or hash conditions; see `reference/rails.md`. |
| 8 | **Missing index on the eager-load / filter foreign key** — even the batched `WHERE fk IN (...)` query | Sequential scan on every reload; the 2-query rewrite is still slow. | Add an index on the foreign key (and any column the preload filters on). |
| 9 | **Pagination × N+1** — an N+1 inside a per-page list | Multiplies on *every* page load, forever. | Same eager-load fixes; verify the association load respects the page's id set. |
| 10 | **Duplicate identical queries in one request** — the same lookup re-issued because a result wasn't memoized | Wasted repeated round-trips even without a loop. | Memoize per request, or rely on the ORM's query cache; hoist the query out of the repeated path. |

The 🟡 tier matters: eager-loading is not free, and the *wrong* eager-load (#6,
#7) can be worse than the N+1 it replaces. Naming the trade-off is the value.

## Guiding principles

- **Load at the boundary, not in the loop.** Declare every association the loop
  will touch on the query that loads the collection. This is the whole game.
- **Prefer two queries to a cartesian JOIN.** For a single `belongs_to`, a JOIN
  is fine. For one or more `has_many`, separate-query preloading avoids row
  explosion. Know which strategy your `includes` picked (see the reference).
- **Push aggregates into the database.** Counts, sums, and existence checks
  belong in `GROUP BY` / counter caches — never counted by iterating in Ruby,
  Python, or JS.
- **Fetch only what you render.** `SELECT *` with a heavy column, or eager-loading
  an association the view never uses, is over-fetching. Select narrowly.
- **Index the foreign keys your eager loads use.** A batched `IN (...)` query
  still needs an index to be fast.
- **Bounded N can be fine.** A loop over three config rows is not an incident.
  Right-size the advice; over-flagging trains people to ignore the tool.
- **Measure in queries.** The unit is query count as a function of N. Every fix
  states the before → after count. That number is the proof.

## Output template

```
## N+1 Query Review

**Stack:** <ORM + framework + version>  ·  **Entry point:** <Controller#action / resolver / job>  ·  **Files reviewed:** <n>

### 🔴 <file:line> — N+1
**Pattern:** <what loops, and which association/aggregate it touches>
**Query cost:** <e.g. "1 + N — one query for posts, then one per post for `author`; ~51 on a 50-row page">
**Fix:**
<before → after code — the eager-load / counter-cache / batch, in the project's ORM idiom>
**Result:** <e.g. "51 queries → 2">

### 🟡 <file:line> — CAUTION
**Pattern / Why / Condition / Recommendation**

### 🟢 <file:line> — OK
<one line: already eager-loaded / batched / bounded — no change>

---
**Summary:** <n N+1, n caution.> Estimated <before> → <after> queries on a typical page. <one-line bottom line.>
```

Always show the fix as something the user can paste in — the corrected query and,
where the query count is the point, the before → after number. A review that says
"this is an N+1" without the rewrite just hands the hard part back to the reader.
