# Prisma (TypeScript / Node): finding and fixing N+1 queries

Prisma Client does **not** lazy-load relations. Accessing a relation
field on an already-fetched record does not trigger a query — the field is
simply `undefined` unless you asked for it with `include` or `select`.
Because of that, N+1 in Prisma is never "accidental lazy loading" the way
it is in Active Record, Hibernate, or the Django ORM. It comes from one of
three concrete coding patterns:

1. **Calling the client inside a loop** — e.g. iterating parents and doing
   `await prisma.post.findMany({ where: { authorId: u.id } })` per parent.
2. **Awaiting the fluent API per row** — `prisma.user.findUnique(...).posts()`
   executed once per user issues one query per user.
3. **A GraphQL field resolver** that runs once per parent object and issues
   a query each time (structurally identical to #1, just hidden behind the
   resolver machinery).

The fix in every case is to move the work into a *single* query using
`include` / `select` (or a single `findMany({ where: { id: { in: ids } } })`),
and to let counts be computed with `_count` instead of fetching rows to call
`.length`.

---

## `include` vs `select`, and `relationLoadStrategy`

`include` and `select` are the two ways to shape what a query returns. They
**cannot be combined at the same level** — a single query uses one or the
other — but they nest freely. See
[Select fields](https://www.prisma.io/docs/orm/prisma-client/queries/select-fields)
and [Relation queries](https://www.prisma.io/docs/orm/prisma-client/queries/relation-queries).

| Aspect | `include` | `select` |
| --- | --- | --- |
| What it does | Returns **all** scalar fields of the model **plus** the named relations | Returns **only** the named fields (scalars and/or relations) |
| Over-fetching risk | High — pulls every column, including large `text`/`json` blobs | Low — you list exactly what you need |
| Relations | Yes: `include: { posts: true }` | Yes: `select: { posts: { select: { id: true } } }` |
| `_count` | `include: { _count: { select: { posts: true } } }` | `select: { _count: { select: { posts: true } } }` |
| Combine both | Not at the same level | Use `select` at the top and `include` **inside** a nested relation |

Rule of thumb: use `include` when you genuinely need whole related records;
use `select` when you need a few fields, and always use `select` to trim wide
tables. Prefer `select` inside `include` to avoid dragging large columns
through a relation:

```ts
// Whole posts (all columns) — fine only if you need them all.
await prisma.user.findMany({ include: { posts: true } });

// Trim: only the columns you render.
await prisma.user.findMany({
  select: {
    id: true,
    name: true,
    posts: { select: { id: true, title: true } },
  },
});
```

### `relationLoadStrategy`: `"join"` vs `"query"`

By default Prisma resolves nested `include`/`select` by sending **separate
queries per relation** and stitching the results together in the client. You
can instead ask the database to do the join with `relationLoadStrategy`, set
per query (or per nested relation).

| Value | How data is loaded | Best when |
| --- | --- | --- |
| `"join"` | One round trip: a database-level `LATERAL JOIN` (PostgreSQL / CockroachDB) or correlated subqueries (MySQL), aggregated into JSON in the DB | Latency-bound workloads; you want a single round trip; joins are cheap in your DB |
| `"query"` | Multiple queries (one per table), merged in the app layer | Very large fan-out where a wide JOIN duplicates parent columns; you want simpler, more indexable individual queries |

```ts
await prisma.user.findMany({
  relationLoadStrategy: "join", // single round trip via LATERAL JOIN
  include: { posts: true },
});
```

`relationLoadStrategy` was introduced behind the `relationJoins` Preview
feature in Prisma 5.10 and reached General Availability in later 6.x
releases; it is supported on PostgreSQL, CockroachDB, and MySQL. Check your
Prisma version and, if still on a version where it is Preview, enable it in
`schema.prisma`:

```prisma
generator client {
  provider        = "prisma-client-js"
  previewFeatures = ["relationJoins"]
}
```

See
[Relation load strategies](https://www.prisma.io/docs/orm/prisma-client/queries/relation-queries#relation-load-strategies).

Both strategies collapse N+1 into a bounded number of queries. The important
point for N+1 hunting is that **neither `"join"` nor `"query"` scales with the
number of parent rows** — a single `findMany` with `include` is O(1) or O(few)
queries regardless of how many users come back, whereas a loop is O(N).

---

## Pattern-by-pattern fixes

Each fix maps to the skill's risk catalog. Query counts assume `U` users,
`P` posts per user, and `M` comments per post.

### 1. Classic N+1 — client called per row

```ts
// BEFORE — 1 + U queries
const users = await prisma.user.findMany();               // 1
const withPosts = await Promise.all(
  users.map(async (u) => ({
    ...u,
    posts: await prisma.post.findMany({                   // U queries
      where: { authorId: u.id },
    }),
  })),
);
```

`Promise.all` runs the U queries concurrently, so wall-clock time may look
acceptable under light load — but it is still U+1 round trips and U+1 units of
database work, and it degrades sharply as `users` grows.

```ts
// AFTER — 1 query (or 2 with relationLoadStrategy "query")
const withPosts = await prisma.user.findMany({
  include: { posts: true },
});
```

**Delta:** `1 + U` → `1` (`"join"`) or `2` (`"query"`).

### 2. Fluent-API-in-a-loop trap

The fluent API (`.posts()`) reads naturally but executes a query **every time
you await it**. Awaiting it per row is N+1 in disguise.

```ts
// BEFORE — 1 + U queries
const users = await prisma.user.findMany();
for (const u of users) {
  // Each fluent traversal is its own SQL query.
  const posts = await prisma.user
    .findUnique({ where: { id: u.id } })
    .posts();                                             // U queries
}

// AFTER — 1 query
const users = await prisma.user.findMany({ include: { posts: true } });
for (const u of users) {
  const posts = u.posts; // already loaded, no query
}
```

**Delta:** `1 + U` → `1`.

### 3. Nested N+1 → nested `include`

```ts
// BEFORE — 1 + U + (U·P) queries
const users = await prisma.user.findMany();               // 1
for (const u of users) {
  const posts = await prisma.post.findMany({              // U
    where: { authorId: u.id },
  });
  for (const p of posts) {
    p.comments = await prisma.comment.findMany({          // U·P
      where: { postId: p.id },
    });
  }
}

// AFTER — 1 query (join) resolving all three levels
const users = await prisma.user.findMany({
  include: { posts: { include: { comments: true } } },
});
```

**Delta:** `1 + U + U·P` → `1` (`"join"`) or `3` (`"query"`).

### 4. Count per row → `_count`

Fetching rows only to read `.length` transfers every row over the wire. Use
`_count`, which pushes the aggregation into the database. See
[Count relations](https://www.prisma.io/docs/orm/prisma-client/queries/aggregation-grouping-summarizing#count-relations).

```ts
// BEFORE — 1 + U queries, and every post row is transferred
const users = await prisma.user.findMany();
for (const u of users) {
  const posts = await prisma.post.findMany({ where: { authorId: u.id } });
  u.postCount = posts.length; // rows fetched just to be counted
}

// AFTER — 1 query, DB returns only the number
const users = await prisma.user.findMany({
  include: { _count: { select: { posts: true } } },
});
// users[i]._count.posts is a number
```

**Delta:** `1 + U` → `1`, plus far less data transferred.

### 5. exists / lookup per row → batch with `in`

```ts
// BEFORE — U queries (one existence/lookup check per id)
for (const id of authorIds) {
  const author = await prisma.user.findUnique({ where: { id } });
  // ...use author
}

// AFTER — 1 query, then index the result in memory
const authors = await prisma.user.findMany({
  where: { id: { in: authorIds } },
});
const byId = new Map(authors.map((a) => [a.id, a]));
for (const id of authorIds) {
  const author = byId.get(id);
}
```

**Delta:** `U` → `1`. (Note: concurrent `findUnique` calls in the same tick
are auto-batched by Prisma — see Gotchas — but an explicit `in` query is
clearer and works even when the calls are sequential.)

### 6. Over-fetching relations → `select` instead of `include`

```ts
// BEFORE — pulls every column of every post, including a large `body` field
await prisma.user.findMany({ include: { posts: true } });

// AFTER — only the fields the view needs
await prisma.user.findMany({
  select: {
    id: true,
    name: true,
    posts: { select: { id: true, title: true } },
  },
});
```

**Delta:** query count unchanged (still 1); payload and DB work drop sharply
when the omitted columns are large (`text`, `json`, `bytes`).

### 7. Over-fetching columns → `select` specific fields

Same tool, applied to a flat query. If a list view shows only names, do not
select the whole row:

```ts
// BEFORE
const users = await prisma.user.findMany();
// AFTER
const users = await prisma.user.findMany({
  select: { id: true, name: true },
});
```

### 8. Missing index on the relation scalar (FK)

An `include`/join or a `where: { authorId: ... }` filter is only fast if the
foreign-key column is indexed. Prisma does **not** create an index on relation
scalar fields automatically (it does for the underlying constraint on some
databases, but do not rely on it). Add one explicitly. See
[Indexes](https://www.prisma.io/docs/orm/prisma-schema/data-model/indexes).

```prisma
model Post {
  id       Int    @id @default(autoincrement())
  authorId Int
  author   User   @relation(fields: [authorId], references: [id])

  @@index([authorId]) // makes the join / where filter index-scan, not seq-scan
}

model Comment {
  id     Int  @id @default(autoincrement())
  postId Int
  post   Post @relation(fields: [postId], references: [id])

  @@index([postId])
}
```

For a single-field index you can also write `@index` inline on the field. This
does not change the query count, but without it each side of the join
degrades to a sequential scan and the "fixed" query can still be slow.

### 9. Pagination × N+1

Paginate the parent and load relations in the **same** query. Prefer cursor
pagination for large tables. See
[Pagination](https://www.prisma.io/docs/orm/prisma-client/queries/pagination).

```ts
// BEFORE — page of users, then N+1 for posts
const users = await prisma.user.findMany({ take: 20, skip: page * 20 });
for (const u of users) {
  u.posts = await prisma.post.findMany({ where: { authorId: u.id } });
}

// AFTER — cursor pagination + include, 1 query per page
const page = await prisma.user.findMany({
  take: 20,
  ...(cursorId ? { skip: 1, cursor: { id: cursorId } } : {}),
  orderBy: { id: "asc" },
  include: { posts: { select: { id: true, title: true } } },
});
```

**Delta per page:** `1 + 20` → `1`.

### 10. Duplicate identical queries → dedupe / DataLoader

When the same lookup fires many times in one request (e.g. the same author id
resolved for many posts), collapse them. Two options: build an `in` batch as
in pattern 5, or use a per-request [DataLoader](https://github.com/graphql/dataloader)
(see next section). Prisma also auto-batches identical concurrent `findUnique`
calls, which removes many duplicates for free.

---

## GraphQL resolvers & DataLoader

The canonical GraphQL N+1: a `posts` list resolver returns U users, and a
field resolver for `User.posts` runs **once per user**, each issuing its own
query.

```ts
// BEFORE — 1 (users) + U (per-user posts resolver)
const resolvers = {
  Query: {
    users: () => prisma.user.findMany(),
  },
  User: {
    // Called once per user object in the result set.
    posts: (parent: { id: number }) =>
      prisma.post.findMany({ where: { authorId: parent.id } }),
  },
};
```

**Fix A — resolve the relation up front with a single `include`.** If the
query always needs posts, load them in the top-level resolver and let the
field resolver read from the parent:

```ts
const resolvers = {
  Query: {
    users: () => prisma.user.findMany({ include: { posts: true } }), // 1
  },
  User: {
    posts: (parent: { posts?: unknown }) => parent.posts, // no query
  },
};
```

**Fix B — DataLoader**, when posts are only sometimes requested and you want
the field resolver to stay lazy. DataLoader coalesces the per-user calls made
in a single tick into one batched query:

```ts
import DataLoader from "dataloader";

// One loader per request (never share across requests — it caches).
function createPostsByAuthorLoader() {
  return new DataLoader<number, Post[]>(async (authorIds) => {
    const posts = await prisma.post.findMany({
      where: { authorId: { in: authorIds as number[] } },
    }); // 1 query for the whole batch
    const byAuthor = new Map<number, Post[]>();
    for (const p of posts) {
      (byAuthor.get(p.authorId) ?? byAuthor.set(p.authorId, []).get(p.authorId)!)
        .push(p);
    }
    // Must return results in the SAME ORDER as the input keys.
    return authorIds.map((id) => byAuthor.get(id) ?? []);
  });
}

const resolvers = {
  User: {
    posts: (parent: { id: number }, _args: unknown, ctx: Ctx) =>
      ctx.loaders.postsByAuthor.load(parent.id), // batched + cached per request
  },
};
```

Two DataLoader contract rules that cause silent bugs if broken: the batch
function must return an array **the same length and order** as the input keys,
and each loader must be **created per request** so its cache does not leak
stale data across users.

---

## Detecting N+1 at runtime

Turn on query logging and count the emitted SQL. If the count grows with the
size of a result set, you have N+1. See
[Logging](https://www.prisma.io/docs/orm/prisma-client/observability-and-logging/logging).

```ts
const prisma = new PrismaClient({ log: ["query"] });
// Each executed SQL statement is printed to stdout.
```

For programmatic counting, subscribe to the `query` event (requires event-style
log config) and assert in tests:

```ts
const prisma = new PrismaClient({
  log: [{ level: "query", emit: "event" }],
});

let count = 0;
prisma.$on("query", () => {
  count++;
});

await loadDashboard();
console.log(`SQL statements: ${count}`); // should be O(1), not O(users)
```

A good regression test asserts that a handler emits a constant number of
queries regardless of dataset size — run it against 1 row and 100 rows and
require the counts to match.

Prisma's own guidance on the N+1 problem enumerates exactly these fixes —
`include`, `in` batching, the fluent API, and DataLoader — see
[Solving the n+1 problem](https://www.prisma.io/docs/orm/prisma-client/queries/query-optimization-performance#solving-the-n1-problem).

---

## Gotchas & version notes

- **Relations are never lazy.** A relation you did not `include`/`select` is
  simply absent from the returned object; reading it does not silently fire a
  query (unlike Active Record / Hibernate). N+1 only appears where you
  explicitly call the client again.
- **Automatic batching of `findUnique`.** Prisma coalesces multiple
  `findUnique` / `findUniqueOrThrow` calls with the same `where`/`select`
  shape that occur in the same event-loop tick into a single `findMany({ where:
  { id: { in: [...] } } })`. This means naive per-row `findUnique` under
  `Promise.all` may already be one query — but it does **not** help sequential
  `await`s in a `for` loop, and it does not batch `findMany`. Do not rely on it
  as your only defense; an explicit `in` batch or DataLoader is predictable.
  See
  [Solving the n+1 problem](https://www.prisma.io/docs/orm/prisma-client/queries/query-optimization-performance#solving-the-n1-problem).
- **`_count` vs fetching + `.length`.** `_count` aggregates in the database and
  returns a number; fetching rows to call `.length` transfers every row. Always
  prefer `_count` for "how many" questions.
- **`include` and `select` cannot be combined at the same level.** Nest
  instead: `select` at the top, `include`/`select` inside a relation.
- **`relationLoadStrategy` availability.** Preview (`relationJoins`) from Prisma
  5.10; GA in later 6.x. Supported on PostgreSQL, CockroachDB, and MySQL only.
  The default remains separate-queries (`"query"`) on versions/databases where
  `"join"` is unavailable — either strategy is bounded and non-N+1.
- **Indexes are your responsibility.** `@@index` / `@index` on relation scalar
  (FK) fields is what makes a corrected join fast; Prisma will not add it for
  you. A single-query rewrite over an unindexed FK can still be slow.
