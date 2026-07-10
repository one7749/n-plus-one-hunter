# Examples

Each folder is a realistic piece of application code expressed two ways:

- `slow.<ext>` — the naive version that issues one query per row (an N+1), often
  with an aggregate-per-row on top.
- `fast.<ext>` — the eager-loaded rewrite, with inline comments explaining the
  loading strategy and stating the before → after query count.

These double as a test corpus: point the skill at a `slow.<ext>` and it should
produce something equivalent to the matching `fast.<ext>`.

| Example | Stack | Core problem |
|---------|-------|--------------|
| [`01-rails-blog-comments`](01-rails-blog-comments/) | Rails / ActiveRecord | N+1 on `post.author` + `count` per post |
| [`02-django-orders`](02-django-orders/) | Django ORM (+ DRF) | Nested N+1 on orders → customer / items |
| [`03-prisma-users-posts`](03-prisma-users-posts/) | Prisma (TypeScript) | Per-row `findMany` + resolver fan-out |
| [`04-sqlalchemy-authors-books`](04-sqlalchemy-authors-books/) | SQLAlchemy 2.0 | Nested N+1 on authors → books → reviews |

Coverage for more ORMs (Sequelize, TypeORM, Ecto) is welcome — see
[CONTRIBUTING.md](../CONTRIBUTING.md).
