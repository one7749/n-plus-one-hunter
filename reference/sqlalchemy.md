# N+1 Queries in SQLAlchemy (2.0 ORM)

In SQLAlchemy, `relationship()` attributes default to `lazy="select"`:
accessing the attribute emits a **separate `SELECT` the first time it is
touched**. Iterate over N parent rows, touch one relationship per row, and
you have issued `1 + N` queries — the classic N+1. It gets worse if the
access happens *after* the loading query (e.g. in a serialization pass), and
worse still one level deeper (nested N+1 costs `1 + N + N·M`). The fix is
almost always an **eager loader option** chosen to match the relationship's
cardinality.

All examples use 2.0-style `select()` + `session.scalars(...)`. Assume:

```python
from __future__ import annotations

from sqlalchemy import ForeignKey, func, select
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    selectinload,
    joinedload,
    subqueryload,
    load_only,
    defer,
    raiseload,
)


class Base(DeclarativeBase):
    pass


class Author(Base):
    __tablename__ = "author"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    # one-to-many collection
    books: Mapped[list["Book"]] = relationship(back_populates="author")


class Book(Base):
    __tablename__ = "book"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"), index=True)
    # many-to-one scalar
    author: Mapped["Author"] = relationship(back_populates="books")
    reviews: Mapped[list["Review"]] = relationship(back_populates="book")


class Review(Base):
    __tablename__ = "review"

    id: Mapped[int] = mapped_column(primary_key=True)
    stars: Mapped[int]
    body: Mapped[str]
    book_id: Mapped[int] = mapped_column(ForeignKey("book.id"), index=True)
    book: Mapped["Book"] = relationship(back_populates="reviews")
```

---

## Loader strategies

The [Relationship Loading Techniques][rlt] docs are the authoritative
reference. The core decision: **use `selectinload` for collections
(one-to-many, many-to-many) and `joinedload` for scalars (many-to-one,
one-to-one).** That one rule avoids the two most common eager-loading
mistakes — the JOIN row-explosion and the `LIMIT` pitfall.

| Strategy         | Option / arg              | SQL it emits                                                                 | Use for                              |
| ---------------- | ------------------------- | ---------------------------------------------------------------------------- | ------------------------------------ |
| Lazy (default)   | `lazy="select"`           | One extra `SELECT` **per parent**, on attribute access → **N+1**             | nothing you loop over                |
| Select IN load   | `selectinload()` / `"selectin"` | **One** extra `SELECT ... WHERE fk IN (...)` for *all* parents at once  | **collections** (one/many-to-many)   |
| Joined load      | `joinedload()` / `"joined"`     | `LEFT OUTER JOIN` folded into the parent query (no extra round trip)    | **scalars** (many-to-one, one-to-one)|
| Subquery load    | `subqueryload()` / `"subquery"` | One extra `SELECT` that re-states the parent query as a subquery         | collections (legacy alt. to selectin)|
| Immediate load   | `immediateload()` / `"immediate"` | Emits the lazy `SELECT` **eagerly, per parent** — still N queries      | rarely; testing / small fixed sets   |
| Raise            | `raiseload()` / `lazy="raise"`  | **No SQL** — raises `InvalidRequestError` on access                     | catching accidental lazy loads in CI |

### Why `selectinload` for collections and `joinedload` for scalars

- **`joinedload` on a collection multiplies rows.** A `LEFT OUTER JOIN` from
  authors to books returns one row per *book*, so an author with 10 books
  appears 10 times. SQLAlchemy de-duplicates via the identity map, but you
  pay for the wide, redundant result set — and if you join **two** sibling
  collections you get a Cartesian product (`len(books) * len(awards)` rows
  per author). Use `selectinload` for each collection instead; it issues one
  additional flat `SELECT ... IN` per collection with no multiplication. See
  [the "what kind of loading to use" guidance][which].

- **`joinedload` + `LIMIT` is a trap.** Because the JOIN inflates the row
  count, a `LIMIT`/`OFFSET` on the outer statement limits *joined rows*, not
  parents — you can silently truncate a parent's collection. When a joined
  eager load is combined with a limit, SQLAlchemy **automatically wraps the
  core query in a subquery** so the limit applies to distinct parents, which
  is correct but can be expensive. Prefer `selectinload`, which applies the
  limit to the parent query and then batches the children in a second
  statement. This is documented under [joined eager loading and
  LIMIT/OFFSET][joinlimit].

- **`joinedload` shines for many-to-one/one-to-one**, where the JOIN adds at
  most one row per parent — no multiplication, no extra round trip.

[rlt]: https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html
[which]: https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html#what-kind-of-loading-to-use
[joinlimit]: https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html#the-zen-of-joined-eager-loading

---

## Pattern-by-pattern fixes

Each pattern shows before → after and the resulting query count for
`N` authors averaging `M` books each.

### 1. Classic N+1 — loop reads a lazy relationship

```python
# BEFORE — 1 query for authors, then 1 per author for books = 1 + N
authors = session.scalars(select(Author)).all()
for author in authors:
    print(author.name, len(author.books))  # each .books access = a SELECT
```

```python
# AFTER — 2 queries total, regardless of N
authors = session.scalars(
    select(Author).options(selectinload(Author.books))
).all()
for author in authors:
    print(author.name, len(author.books))  # already loaded, no SQL
```

`1 + N → 2`.

### 2. N+1 hidden in a serialization loop

The lazy access is easy to miss when it lives inside a Pydantic/marshmallow
model or a `to_dict()`. The fix is identical — eager-load before serializing.

```python
# BEFORE — books is lazy; Pydantic triggers a SELECT per author while dumping
authors = session.scalars(select(Author)).all()
payload = [AuthorSchema.model_validate(a).model_dump() for a in authors]
# ^ each model_validate reads a.books → 1 + N

# AFTER
authors = session.scalars(
    select(Author).options(selectinload(Author.books))
).all()
payload = [AuthorSchema.model_validate(a).model_dump() for a in authors]  # 2
```

### 3. Nested N+1 — one level deeper

Chain loader options to walk the graph. Chaining `selectinload` keeps each
level a single batched query.

```python
# BEFORE — 1 + N (books) + N·M (reviews per book)
authors = session.scalars(select(Author)).all()
for author in authors:
    for book in author.books:
        total_stars = sum(r.stars for r in book.reviews)
```

```python
# AFTER — 3 queries: authors, all books, all reviews
authors = session.scalars(
    select(Author).options(
        selectinload(Author.books).selectinload(Book.reviews)
    )
).all()
for author in authors:
    for book in author.books:
        total_stars = sum(r.stars for r in book.reviews)
```

`1 + N + N·M → 3`.

### 4. Count/aggregate per row — don't `len()` a loaded collection

`len(author.books)` forces the whole collection to load just to count it. If
you only need the number, push the aggregate into SQL with `func.count` +
`GROUP BY`.

```python
# BEFORE — loads every book of every author only to count them
authors = session.scalars(select(Author)).all()
counts = {a.id: len(a.books) for a in authors}  # 1 + N, plus all book rows
```

```python
# AFTER — one grouped query, counts computed in the database
rows = session.execute(
    select(Author.id, func.count(Book.id))
    .join(Book, Book.author_id == Author.id, isouter=True)
    .group_by(Author.id)
).all()
counts = {author_id: n for author_id, n in rows}  # 1 query
```

If you want the `Author` objects *and* the count together, add the count as a
second column and iterate `session.execute(...)` rows, or map a hybrid /
`column_property` with `func.count`.

### 5. exists/lookup per row — batch with `IN`

```python
# BEFORE — one existence check per author = 1 + N
flagged = set()
for author in session.scalars(select(Author)):
    has_5_star = session.scalar(
        select(func.count()).select_from(Review)
        .join(Book).where(Book.author_id == author.id, Review.stars == 5)
    )
    if has_5_star:
        flagged.add(author.id)
```

```python
# AFTER — one query gathers every matching author id
ids = list(session.scalars(select(Author.id)))
flagged = set(
    session.scalars(
        select(Author.id)
        .join(Book).join(Review)
        .where(Author.id.in_(ids), Review.stars == 5)
        .distinct()
    )
)  # 2 queries total (or 1 if you already have the ids)
```

The general shape: collect keys, issue a single `WHERE key IN (...)`, then
join results back in Python by key.

### 6. Cartesian blowup — two collections via `joinedload`

```python
# BEFORE — joining two collections multiplies rows:
#   len(books) * len(awards) rows PER author
authors = session.scalars(
    select(Author).options(
        joinedload(Author.books),
        joinedload(Author.awards),
    )
).unique().all()
```

```python
# AFTER — each collection batched independently, no multiplication
authors = session.scalars(
    select(Author).options(
        selectinload(Author.books),
        selectinload(Author.awards),
    )
).all()  # 3 queries: authors + books + awards
```

Note: `joinedload` of a collection also requires `.unique()` on the result
to de-duplicate parents; `selectinload` does not.

### 7. Over-fetching columns — `load_only()` / `defer()`

If a `Review.body` is a large TEXT column you don't need in a list view,
stop hauling it over the wire.

```python
# Load only the columns you need on the parent...
select(Book).options(load_only(Book.id, Book.title))

# ...or defer specific heavy columns until (if) accessed.
select(Review).options(defer(Review.body))

# Combine with an eager loader on the relationship:
select(Author).options(
    selectinload(Author.books).load_only(Book.id, Book.title)
)
```

See [Limiting which columns load][cols].

[cols]: https://docs.sqlalchemy.org/en/20/orm/queryguide/columns.html

### 8. Missing index on the FK

An N+1 hides a second problem: each child lookup filters on the foreign key,
and `selectinload` issues `WHERE author_id IN (...)`. Without an index on
`author_id`, that's a table scan. Index every FK you load or join on.

```python
class Book(Base):
    __tablename__ = "book"
    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"), index=True)
```

Or with a named / composite index:

```python
from sqlalchemy import Index

class Book(Base):
    __tablename__ = "book"
    # ...
    __table_args__ = (Index("ix_book_author_id", "author_id"),)
```

SQLAlchemy does **not** create an index on `ForeignKey` automatically — you
must ask for one.

### 9. Pagination × N+1

Paginate the parents, then eager-load — but pick a loader that respects the
`LIMIT`. `selectinload` applies the limit to the parent query and batches
children separately, which is what you want.

```python
# CORRECT — LIMIT applies to authors; books batched in a 2nd query
page = session.scalars(
    select(Author)
    .options(selectinload(Author.books))
    .order_by(Author.id)
    .limit(20)
    .offset(page_num * 20)
).all()
```

With `joinedload` on a **collection** + `LIMIT`, SQLAlchemy has to wrap the
statement in a subquery so the limit counts distinct parents (see the
LIMIT pitfall above). It works but is heavier — reserve `joinedload` +
`LIMIT` for **scalar** (`many-to-one`) relationships, where no row
multiplication occurs.

### 10. Duplicate identical queries — lean on the identity map

Within one `Session`, `session.get(Model, pk)` returns the already-loaded
instance from the **identity map** without hitting the database, and
repeated identical `select()`s still round-trip unless you dedupe. If a loop
fetches the same parent repeatedly, hoist the fetch out or use
`session.get`:

```python
# BEFORE — same author fetched once per book
for book in books:
    author = session.get(Author, book.author_id)  # 1st time queries; then cached

# BETTER — batch the distinct ids once
author_ids = {b.author_id for b in books}
authors = {
    a.id: a
    for a in session.scalars(select(Author).where(Author.id.in_(author_ids)))
}
for book in books:
    author = authors[book.author_id]  # pure dict lookup
```

`session.get()` already consults the identity map first, so it will not
re-query a PK it has seen — but a single batched `IN` is still fewer round
trips than N `get()`s for N distinct ids.

---

## `raiseload` — fail loudly on N+1

The most effective way to *keep* N+1 out is to make an accidental lazy load
throw instead of silently issuing SQL. Two ways:

**Per relationship** — declare it never-lazy:

```python
class Author(Base):
    __tablename__ = "author"
    id: Mapped[int] = mapped_column(primary_key=True)
    books: Mapped[list["Book"]] = relationship(lazy="raise")
```

Now `author.books` raises `InvalidRequestError` unless you eager-loaded it.
Use `lazy="raise_on_sql"` to allow access when it can be satisfied without
emitting SQL.

**Per query** — block everything not explicitly loaded:

```python
authors = session.scalars(
    select(Author).options(
        selectinload(Author.books),
        raiseload("*"),  # any OTHER lazy relationship access now raises
    )
).all()
```

This is ideal in tests/CI: write the query with the loaders you expect, add
`raiseload("*")`, and any future code that touches an un-loaded relationship
fails the test instead of quietly regressing performance. See
[`raiseload`][raise].

[raise]: https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html#preventing-unwanted-lazy-loads-using-raiseload

---

## Detecting N+1 at runtime

**Echo the SQL** while developing:

```python
engine = create_engine("postgresql+psycopg://...", echo=True)
# every statement (and its parameters) is logged to stderr
```

Or enable the logger without touching engine construction:

```python
import logging
logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)
```

**Count queries with an event listener** — the reliable way to assert on
query counts in tests:

```python
from sqlalchemy import event

class QueryCounter:
    def __init__(self, engine):
        self.engine = engine
        self.count = 0

    def _callback(self, conn, cursor, statement, params, context, executemany):
        self.count += 1

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._callback)
        return self

    def __exit__(self, *exc):
        event.remove(self.engine, "before_cursor_execute", self._callback)


with QueryCounter(engine) as qc:
    authors = session.scalars(
        select(Author).options(selectinload(Author.books))
    ).all()
    for a in authors:
        _ = len(a.books)
assert qc.count == 2, f"expected 2 queries, got {qc.count}"  # regression guard
```

`before_cursor_execute` fires once per statement sent to the DBAPI, so the
counter measures true round trips. Combine with `raiseload("*")` for
belt-and-suspenders protection.

---

## Gotchas & version notes

- **`lazy="select"` is the default.** Every relationship you don't
  explicitly configure or eager-load is an N+1 waiting to happen.

- **`DetachedInstanceError` after the session closes.** Accessing a lazy
  relationship on an object whose `Session` has been closed/committed (with
  `expire_on_commit=True`, the default) raises
  `DetachedInstanceError: ... is not bound to a Session`. This commonly
  surfaces when you return ORM objects from a request handler and serialize
  them after the session context exits. The fix is the same as for N+1:
  eager-load everything you'll need *before* the session ends (or set
  `expire_on_commit=False`, understanding the staleness trade-off).

- **`selectin` vs `subquery`.** Both batch a collection into one extra
  query. `selectinload` uses `WHERE fk IN (...)` and is generally preferred:
  it doesn't re-run the (possibly expensive) parent query, and it plays well
  with `LIMIT`. `subqueryload` re-states the original query as a subquery,
  which can be slow for complex parent queries and interacts awkwardly with
  `LIMIT`/`OFFSET`. Prefer `selectinload` unless profiling says otherwise.

- **`selectinload` and composite/large IN lists.** For very large parent
  sets, the `IN (...)` list is chunked automatically (500 per batch by
  default), so you may see a *few* child queries rather than exactly one —
  still O(1)-ish, not O(N).

- **1.x `Query` vs 2.0 `select()`.** Legacy `session.query(Author)` still
  works but is superseded by `session.scalars(select(Author))`. Loader
  options are identical across both APIs — `.options(selectinload(...))`.
  New code should use the 2.0 `select()` style shown throughout this file.
