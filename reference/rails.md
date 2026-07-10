# Ruby on Rails / ActiveRecord — N+1 Reference

In ActiveRecord, associations are **lazy by default**: `post.author` fires a
`SELECT` the first time you touch it, and Rails does *not* remember that you did
the same thing on the previous row. Iterate over a collection and read one
association per element and you get the canonical **N+1**: one query to load the
parent set, then N more — one per row — to load the association.

```ruby
Post.limit(100).each { |p| puts p.author.name }
# 1 query for posts + 100 queries for authors = 101 queries
```

The fix is almost always to **eager-load at the boundary** where you know the
full set of parents: turn `1 + N` into `1 + 1` (separate preload) or `1` (JOIN).
The rest of this file is about choosing the right tool and applying it to each
pattern in the risk catalog.

---

## 1. The eager-loading API

ActiveRecord gives you four relation methods in this area. They are *not*
interchangeable — they generate different SQL and have different failure modes.

| Method | SQL strategy | Populates association? | Can filter/sort on the association? | Row duplication risk |
|---|---|---|---|---|
| [`preload`](https://api.rubyonrails.org/classes/ActiveRecord/QueryMethods.html#method-i-preload) | Separate query per association, `WHERE id IN (...)` | Yes | **No** — raises if you `where` on it | None |
| [`eager_load`](https://api.rubyonrails.org/classes/ActiveRecord/QueryMethods.html#method-i-eager_load) | Single `LEFT OUTER JOIN` | Yes | Yes | **Yes** (has_many) |
| [`includes`](https://guides.rubyonrails.org/active_record_querying.html#eager-loading-associations) | *Chooses* preload **or** eager_load automatically | Yes | Yes, but see the `references` rule | Yes, only when it picks eager_load |
| [`joins`](https://guides.rubyonrails.org/active_record_querying.html#joining-tables) | `INNER JOIN` | **No** | Yes (in SQL) | Filters, doesn't load |

### What each one emits

```ruby
# preload — two queries, no join
Post.preload(:author).to_a
#   SELECT * FROM posts
#   SELECT * FROM authors WHERE authors.id IN (1,2,3,...)

# eager_load — one query with a LEFT OUTER JOIN
Post.eager_load(:author).to_a
#   SELECT posts.*, authors.* FROM posts
#     LEFT OUTER JOIN authors ON authors.id = posts.author_id

# joins — INNER JOIN, but the association is NOT loaded
Post.joins(:author).where(authors: { active: true })
#   SELECT posts.* FROM posts INNER JOIN authors ...
#   post.author here STILL fires a new query → N+1 returns
```

> `joins` is for **filtering** by an associated table, not for loading it. If
> you `joins(:author)` and then read `post.author`, you have re-created the N+1.
> Use `joins` to narrow, and `preload`/`includes` to load.

### The `includes` decision rule (Rails' #1 eager-loading gotcha)

`includes` does not commit to a strategy up front. At query-build time it picks:

- **preload** (two queries) — the default, whenever nothing forces a join.
- **eager_load** (one `LEFT OUTER JOIN`) — as soon as the query *references* the
  association in a `where`, `order`, etc., because a separate query physically
  cannot filter on a table it doesn't join.

The trap is *how* Rails detects that reference:

```ruby
# Hash condition — Rails infers the reference, upgrades to eager_load. Works.
Post.includes(:author).where(authors: { active: true })

# String condition — Rails CANNOT see "authors" inside raw SQL.
# It stays on preload, the JOIN is absent, and you get:
#   ActiveRecord::StatementInvalid: no such column: authors.active
Post.includes(:author).where("authors.active = ?", true)

# Fix: tell Rails explicitly with .references — forces eager_load.
Post.includes(:author).references(:author).where("authors.active = ?", true)
```

Rule of thumb: **any string SQL fragment that names an included association's
table needs a matching `.references(:assoc)`.** Hash conditions
(`where(authors: { ... })`) reference automatically. See the
[Rails Guide on conditions with eager loading](https://guides.rubyonrails.org/active_record_querying.html#specifying-conditions-on-eager-loaded-associations).

### Which to reach for

- **Default to `preload`** for pure "load this data too" — two clean indexed
  `IN` queries, no join, no row multiplication.
- **Use `eager_load`** only when you genuinely need to filter/sort on the
  association *in one query* — and only for `belongs_to`/`has_one`, or a single
  `has_many`.
- **Use `includes`** when you want Rails to pick, and you're aware of the
  `references` requirement.
- **Never eager-load two `has_many`s with `eager_load`** — that is the cartesian
  trap (pattern 6 below); use `preload`.

---

## 2. Pattern-by-pattern fixes

Each maps to an entry in the skill's risk catalog. Query counts assume N parent
rows.

### 1. Classic N+1 (`belongs_to`/`has_one` per row)

```ruby
# BEFORE — 1 + N
Post.limit(50).each { |p| p.author.name }        # 51 queries

# AFTER — 1 + 1
Post.includes(:author).limit(50).each { |p| p.author.name }   # 2 queries
```

### 2. N+1 hidden in a serializer / view partial / API response

The loop is invisible — it's inside `_post.html.erb`, a Jackbox/JBuilder
template, or an `ActiveModel::Serializer`. The fix lives in the **controller /
query boundary**, not the view.

```ruby
# app/views/posts/_post.html.erb  →  <%= post.author.name %>   (N+1 per post)

# app/controllers/posts_controller.rb — fix at the source:
def index
  @posts = Post.includes(:author).page(params[:page])
end
```

A serializer that also emits comment authors needs the nested form (next).

### 3. Nested N+1 (association-of-association)

```ruby
# BEFORE — comments loaded, but each comment.author is a fresh query
Post.includes(:comments).each do |p|
  p.comments.each { |c| c.author.name }          # 1 + 1 + (comments) queries
end

# AFTER — nested hash preloads comments AND their authors
Post.includes(comments: :author).each do |p|
  p.comments.each { |c| c.author.name }          # 3 queries total
end

# Multiple / deeper branches:
Post.includes(:author, comments: [:author, :reactions])
```

### 4. Count / aggregate per row

`parent.children.count` runs a `SELECT COUNT(*)` **every** iteration. Two fixes:

**(a) Counter cache** — best when you read the count often.

```ruby
# app/models/comment.rb
class Comment < ApplicationRecord
  belongs_to :post, counter_cache: true   # maintains posts.comments_count
end

# migration
add_column :posts, :comments_count, :integer, null: false, default: 0
# then backfill: Post.find_each { |p| Post.reset_counters(p.id, :comments) }

# read — zero extra queries, it's a plain column:
post.comments_count
```

See [`counter_cache`](https://api.rubyonrails.org/classes/ActiveRecord/Associations/ClassMethods.html#module-ActiveRecord::Associations::ClassMethods-label-Options)
in the API docs.

**(b) Grouped aggregate** — best for a one-off list, no schema change.

```ruby
# BEFORE — 1 + N COUNT queries
Post.limit(50).each { |p| p.comments.count }

# AFTER — 2 queries: posts, then one grouped COUNT
counts = Comment.where(post_id: post_ids).group(:post_id).count
# => { 1 => 12, 2 => 3, ... }

# or fold it into the list query with left_joins (LEFT so zero-comment posts
# still appear):
Post.left_joins(:comments).group(:id).select("posts.*, COUNT(comments.id) AS comments_count")
```

### 5. `exists?` / lookup per row → preload a set

```ruby
# BEFORE — one EXISTS query per user
users.each { |u| flagged << u if Ban.exists?(user_id: u.id) }   # 1 + N

# AFTER — load the set once, test in Ruby
banned_ids = Ban.where(user_id: users.map(&:id)).pluck(:user_id).to_set
users.each { |u| flagged << u if banned_ids.include?(u.id) }    # 2 queries
```

### 6. Cartesian blowup — two `has_many`s eager-loaded via JOIN

`eager_load` (and `includes` when it upgrades to a join) of **two** collections
produces `comments_count × tags_count` duplicated rows per post — memory and
time blow up even though the query "count" looks fine.

```ruby
# BAD — LEFT JOIN comments AND tags: 20 comments × 5 tags = 100 rows per post
Post.eager_load(:comments, :tags)

# GOOD — preload issues one separate IN query per association, no multiplication
Post.preload(:comments, :tags)          # 3 queries, N rows

# includes picks preload here automatically (no references), so this is fine too:
Post.includes(:comments, :tags)
```

Rule: eager_load **at most one** `has_many` per query; preload the rest.

### 7. Over-fetching columns (`SELECT *` incl. heavy columns)

```ruby
# BEFORE — pulls a huge `body`/`payload` column you don't render
Post.all.each { |p| p.title }

# AFTER — select only what you use
Post.select(:id, :title, :author_id).each { |p| p.title }

# pluck — skip model instantiation entirely for pure values
Post.where(published: true).pluck(:id, :title)   # => [[1,"..."],[2,"..."]]
```

Note: a `select` that omits a column makes that attribute raise
`ActiveModel::MissingAttributeError` if later accessed — only select-narrow when
you know the read set.

### 7b. `includes` staying lazy on a string condition

Covered in §1 — the failure is a `StatementInvalid` (missing column) or a
silent N+1. Fix with `.references(:assoc)`.

### 8. Missing index on the eager-load / filter FK

Preload's `WHERE author_id IN (...)` and any `joins` on a FK are only fast with
an index on that FK. Rails does **not** add FK indexes automatically for plain
`t.integer :author_id`; `t.references`/`t.belongs_to` add one by default.

```ruby
# migration
add_index :comments, :post_id
# or, with a real FK constraint:
add_reference :comments, :post, foreign_key: true, index: true
```

### 9. Pagination × N+1

Eager-load **before** paginating so the loaded set is only the current page —
`includes` composes with `page`/`limit`:

```ruby
# 2 queries for THIS page (not the whole table)
Post.includes(:author, comments: :author).page(params[:page]).per(25)
```

Never `includes` the full table and then slice in Ruby — that eager-loads
everything.

### 10. Duplicate identical queries in one request → memoize / query cache

```ruby
# BEFORE — same lookup fired in several partials
def current_site = Site.find_by(host: request.host)   # called 6× → 6 queries

# AFTER — memoize per instance/request
def current_site
  @current_site ||= Site.find_by(host: request.host)  # 1 query
end
```

Rails also wraps each request in an
[SQL query cache](https://guides.rubyonrails.org/caching_with_rails.html#sql-caching):
identical SQL within one request returns the cached result. Memoization still
wins because it also skips the *identity map* miss and any Ruby work.

---

## 3. `strict_loading` — make lazy loads fail loudly (Rails 6.1+)

The surest way to stop N+1 regressions is to make an accidental lazy load
**raise** instead of silently querying. Rails 6.1 added
[`strict_loading`](https://guides.rubyonrails.org/active_record_querying.html#strict-loading)
at several scopes:

```ruby
# Per record / relation — raises on any not-yet-loaded association access:
post = Post.strict_loading.first
post.author            # => ActiveRecord::StrictLoadingViolationError
Post.includes(:author).strict_loading.each { |p| p.author }   # OK, preloaded

# Turn an already-loaded record strict:
post.strict_loading!

# Per association — this one always demands eager loading:
class Post < ApplicationRecord
  has_many :comments, strict_loading: true
end

# App-wide default:
# config/application.rb
config.active_record.strict_loading_by_default = true

# Choose raise vs log (log is handy for staged rollout):
config.active_record.action_on_strict_loading_violation = :raise   # or :log
```

Pattern: enable `strict_loading_by_default` in **test/CI** so any N+1 breaks a
spec, and start with `:log` in production before flipping to `:raise`.

---

## 4. Detecting N+1 at runtime

### The Bullet gem

[Bullet](https://github.com/flyerhzm/bullet) watches queries during a request
and flags:

- **N+1 queries** — "you should add `.includes(...)`" with the exact call site.
- **Unused eager loading** — you `includes`'d something you never touched.
- **Missing counter caches**.

```ruby
# Gemfile
group :development, :test do
  gem "bullet"
end

# config/environments/development.rb
config.after_initialize do
  Bullet.enable        = true
  Bullet.bullet_logger = true     # log/bullet.log
  Bullet.rails_logger  = true     # inline in the Rails log
  Bullet.raise         = true     # in TEST: fail the spec on an N+1
end
```

### Reading query logs / notifications

The dev log already shows the smoking gun — the same query repeated with
different IDs:

```
Author Load  SELECT "authors".* FROM "authors" WHERE "authors"."id" = 1 LIMIT 1
Author Load  SELECT "authors".* FROM "authors" WHERE "authors"."id" = 2 LIMIT 1
...
```

For programmatic counting, subscribe to the `sql.active_record`
[notification](https://guides.rubyonrails.org/active_support_instrumentation.html#sql-active-record):

```ruby
count = 0
callback = ->(*) { count += 1 }
ActiveSupport::Notifications.subscribed(callback, "sql.active_record") do
  get "/posts"
end
puts "#{count} SQL queries"    # assert on this in a request spec
```

(This is essentially what the `assert_queries`-style test helpers do.)

---

## 5. Gotchas & version notes

### `count` vs `size` vs `length` on an association

| Call | Behavior | When it's right |
|---|---|---|
| `posts.count` | **Always** fires `SELECT COUNT(*)` | You have not (and won't) load the records |
| `posts.length` | Loads **all** records into memory, counts in Ruby | You're about to iterate them anyway |
| `posts.size` | Uses the loaded collection if loaded; else `COUNT(*)`; uses the counter cache column if present | Safe default — avoids a query when data is already in hand |

In a view that has already eager-loaded `comments`, use `comments.size` (no
extra query) — `comments.count` would fire a needless `COUNT` per post,
re-introducing the aggregate N+1.

### `includes` requires `references` for string conditions

Repeating §1 because it bites everyone: `includes(:x).where("x.col = ?")` throws
a missing-column error until you add `.references(:x)`. Hash conditions don't
need it.

### JOIN row-duplication surprise

`eager_load`/`includes`-as-join on a `has_many` returns the parent once per
child at the SQL level. ActiveRecord de-dupes the *objects* for you, but a raw
`joins(:comments)` does **not** — `Post.joins(:comments)` yields one `Post` per
comment. Add `.distinct` if you only want unique parents.

### `pluck` bypasses instantiation

`pluck` returns raw values straight from the DB — no model objects, no
callbacks, no `after_find`. Fast, but you lose model methods and any decorator
logic. Use it for lookups and sets, not when you need behavior.

### Version notes

- `strict_loading` (record/association/default) — **Rails 6.1+**.
- `left_joins` is an alias of `left_outer_joins` — **Rails 5.0+**.
- `strict_loading_by_default` and
  `action_on_strict_loading_violation` — **Rails 6.1+**.
