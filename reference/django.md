# N+1 Queries in the Django ORM

In Django, related objects are **lazy by default**: a `ForeignKey`,
`OneToOneField`, reverse relation, or `ManyToManyField` is not loaded when the
parent row is fetched. The database query fires the moment you *access the
attribute* — `order.customer`, `order.items.all()`, `parent.children.count()`.
Put that access inside a loop over N parent rows and you get the classic N+1:
one query for the list, then one more per row.

The fix is almost always to **move the loading to the queryset boundary** with
[`select_related`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-related)
or
[`prefetch_related`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#prefetch-related),
so the ORM fetches everything in a bounded number of queries before the loop
runs.

---

## `select_related` vs `prefetch_related` — the core decision

This one choice resolves most N+1 bugs. Pick by **relationship cardinality**.

| | `select_related` | `prefetch_related` |
|---|---|---|
| Mechanism | SQL `JOIN`, values populated in the same row | Second query, joined to the first in Python |
| Queries added | 0 (folded into the main query) | 1 per relation prefetched |
| Works for | `ForeignKey`, `OneToOneField` (forward, to-one) | reverse `ForeignKey`, `ManyToManyField`, and forward FK/O2O too |
| Cannot do | Reverse FK, `ManyToManyField` (would multiply rows) | — |
| Row cost | Widens each row; safe for to-one | Avoids the row blow-up of joining a to-many |
| Filter the related set | No (it's a plain JOIN) | Yes, via a `Prefetch` object |
| Typical use | `order.customer.name` | `order.items.all()`, `article.tags.all()` |

**Rule of thumb:** if following the relation yields **exactly one** related
object, use `select_related` (a JOIN is cheap and free of extra round-trips). If
it yields **many** related objects, use `prefetch_related` (a JOIN there would
multiply your parent rows — see the Cartesian pattern below).

### What SQL each emits

`select_related('customer')` on `Order` produces a single joined query:

```sql
SELECT order.*, customer.*
FROM order
JOIN customer ON customer.id = order.customer_id;
```

`prefetch_related('items')` on a list of orders produces **two** queries:

```sql
SELECT * FROM order;                       -- main query
SELECT * FROM item WHERE item.order_id IN (1, 2, 3, ...);  -- one prefetch
```

Django then stitches the items onto their parent orders in Python and caches the
result on each instance, so `order.items.all()` in the loop hits no database.

They compose: `select_related` and `prefetch_related` can be chained, and a
`prefetch_related` lookup can itself span a `select_related` (see nested
patterns).

---

## Pattern-by-pattern fixes

Query counts below assume **N** parent rows and, where relevant, **M** children
per parent.

### 1. Classic N+1 — a ForeignKey read per row

```python
# BEFORE — 1 + N queries
for order in Order.objects.all():          # 1 query
    print(order.customer.name)             # +1 per order (to-one FK)

# AFTER — 1 query
for order in Order.objects.select_related('customer'):
    print(order.customer.name)             # served from the JOIN
```

`1 + N → 1`.

### 2. N+1 hidden in a template loop

The Django template `{{ order.customer.name }}` is just attribute access, so the
same lazy load fires once per iteration of `{% for order in orders %}`. There is
no template-level fix — eager-load in the **view** before rendering:

```python
# views.py
orders = Order.objects.select_related('customer')   # not Order.objects.all()
```

`1 + N → 1`. (The DRF-serializer variant of this pattern is in its own section
below.)

### 3. Nested N+1 — association of an association

Each order has many comments, and each comment has an author:

```python
# BEFORE — 1 + N + N*M queries
for order in Order.objects.all():          # 1
    for comment in order.comments.all():   # +1 per order  (reverse FK)
        print(comment.author.name)         # +1 per comment (to-one FK)

# AFTER — 3 queries total, independent of N and M
qs = Order.objects.prefetch_related('comments__author')
```

`prefetch_related('comments__author')` runs one query for orders, one for their
comments, one for those comments' authors. The `__author` leg is a to-one FK but
is fetched as part of the prefetch chain (equivalently you can build a
`Prefetch('comments', queryset=Comment.objects.select_related('author'))` to
fold it into a JOIN). `1 + N + N*M → 3`.

### 4. Count/aggregate per row

```python
# BEFORE — 1 + N queries (each .count() is its own SELECT COUNT(*))
for order in Order.objects.all():
    print(order.items.count())

# AFTER — 1 query
from django.db.models import Count
qs = Order.objects.annotate(num_items=Count('items'))
for order in qs:
    print(order.num_items)                 # a plain attribute, no query
```

`1 + N → 1`. Note: annotating a `Count` across **two** different to-many
relations in one query multiplies rows and inflates the counts — use
`Count('items', distinct=True)` or split into separate annotations/subqueries.

### 5. `exists()` / lookup per row

```python
# BEFORE — 1 + N queries
for order in Order.objects.all():
    if order.items.filter(backordered=True).exists():
        flag(order)

# AFTER — prefetch the (filtered) set once, test it in Python
from django.db.models import Prefetch
qs = Order.objects.prefetch_related(
    Prefetch(
        'items',
        queryset=Item.objects.filter(backordered=True),
        to_attr='backordered_items',
    )
)
for order in qs:
    if order.backordered_items:            # list truthiness, no query
        flag(order)
```

`1 + N → 2`. (Alternatively, annotate an `Exists(...)` subquery for a
single-query answer without materializing the items.)

### 6. Cartesian / row blow-up — using the wrong tool

`select_related` across a **to-many** relation multiplies rows: joining N orders
to M items each yields N*M rows, every order's columns repeated M times. Django
forbids `select_related` on reverse FK / M2M for exactly this reason, but you can
still trip it with `prefetch_related` misuse or multi-valued JOINs in raw
annotations.

```python
# WRONG — a single query fanned out to N*M rows, orders duplicated
Order.objects.select_related('items')      # raises: 'items' is not a FK/O2O

# RIGHT — keep to-one on the JOIN, put to-many on a separate prefetch
Order.objects.select_related('customer').prefetch_related('items')
```

Rule: **to-one → `select_related`, to-many → `prefetch_related`.** Stacking
multiple independent `prefetch_related` calls is fine — each is its own query,
so they add, they don't multiply.

### 7. Over-fetching columns

By default every column is loaded, including heavy `TextField`s you never read.

```python
# BEFORE — SELECT * , pulls order.raw_payload (a big TextField) for nothing
for order in Order.objects.select_related('customer'):
    print(order.number, order.customer.name)

# AFTER — fetch only what you use
qs = (Order.objects
      .select_related('customer')
      .only('number', 'customer__name'))   # deferred fields load lazily if touched
```

Options: [`only()`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#only)
(whitelist), [`defer()`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#defer)
(blacklist) — both return model instances but re-query if you touch a deferred
field. For read-only reporting where you don't need model instances at all,
[`values()`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#values)
/ [`values_list()`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#values-list)
skip model construction entirely:

```python
Order.objects.values('number', 'customer__name')          # list of dicts
Order.objects.values_list('number', 'customer__name')     # list of tuples
Order.objects.values_list('id', flat=True)                # flat list of ids
```

Query count is unchanged; this cuts bytes transferred and object-construction
cost. Beware: touching a field you deferred re-introduces an N+1.

### 8. Missing index on the FK used by the filter/prefetch

A `ForeignKey`/`OneToOneField` is indexed by default, but the `IN (...)` lookup
a prefetch runs against the **child** table needs the child's FK column indexed —
which it is, by default. You still need explicit indexes for:

```python
class Item(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE)  # FK: indexed

    # A non-FK column you filter the prefetch on:
    backordered = models.BooleanField(default=False, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['order', 'backordered']),  # composite
        ]
```

Without the index the prefetch's `WHERE order_id IN (...) AND backordered` does a
sequential scan per query — the query *count* is right but each query is slow.
Use `db_index=True` for a single column,
[`Meta.indexes`](https://docs.djangoproject.com/en/5.2/ref/models/options/#indexes)
for composite/partial indexes.

### 9. Pagination × N+1

Eager-loading must be applied to the queryset **before** it is sliced by the
paginator, and it must survive slicing:

```python
# BEFORE — Paginator slices, then the template loops -> N+1 per page
paginator = Paginator(Order.objects.all(), 25)

# AFTER — eager-load once; the prefetch runs against just the page's rows
qs = Order.objects.select_related('customer').prefetch_related('items')
paginator = Paginator(qs, 25)
```

`select_related`/`prefetch_related` are lazy and slice-safe, so the JOIN and the
`IN (...)` prefetch execute only for the 25 rows on the page — not the whole
table. Per page: `1 + N → 2` (one page query + one prefetch).

### 10. Duplicate identical queries in one request

The same lookup issued from several code paths in one request (e.g. a settings
row, a `.get()` on the current user's profile) runs repeatedly.

```python
from django.utils.functional import cached_property

class OrderService:
    @cached_property
    def current_settings(self):            # computed once per instance
        return Settings.objects.get(active=True)
```

Options: `functools.lru_cache` for pure functions, `django.utils.functional`'s
`cached_property` for per-instance memoization, or the cache framework for
cross-request reuse. QuerySets already cache their own results once evaluated —
the trap is re-issuing `Model.objects.get(...)` fresh each call.

---

## DRF serializers — the most common hidden N+1

A [Django REST Framework](https://www.django-rest-framework.org/) serializer
runs its field logic **once per object in the list**. A nested serializer or a
`SerializerMethodField` that touches a relation is therefore an N+1 that never
appears in the view code — it hides in `to_representation`.

```python
# BEFORE — serializers.py
class OrderSerializer(serializers.ModelSerializer):
    customer_name = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = ['id', 'number', 'customer_name', 'item_count']

    def get_customer_name(self, obj):
        return obj.customer.name           # +1 per order  (to-one FK)

    def get_item_count(self, obj):
        return obj.items.count()           # +1 per order  (COUNT per row)

# views.py
class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    queryset = Order.objects.all()         # <-- the bug lives here: no eager load
```

Listing 100 orders here is `1 + 100 + 100` queries. The serializer is fine as
written; the fix belongs in the **ViewSet's queryset**:

```python
# AFTER — views.py
from django.db.models import Count

class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer

    def get_queryset(self):
        return (
            Order.objects
            .select_related('customer')            # customer_name via JOIN
            .annotate(num_items=Count('items'))    # item_count precomputed
        )
```

Then read the annotation in the serializer instead of counting:

```python
    def get_item_count(self, obj):
        return obj.num_items               # attribute, no query
```

`1 + 2N → 2` queries regardless of page size. For a **nested** serializer
(`items = ItemSerializer(many=True)`) add `.prefetch_related('items')`; for
items-with-their-own-relation, `prefetch_related('items__product')`. The
principle: **the ViewSet owns eager-loading, the serializer just reads.**

---

## Detecting N+1 at runtime

| Tool | How it surfaces N+1 |
|---|---|
| [`nplusone`](https://github.com/jmcarp/nplusone) | Instruments the ORM and logs/raises when a lazily-loaded relation is accessed that could have been eager-loaded. Best as a warning in dev/CI. |
| [`django-debug-toolbar`](https://django-debug-toolbar.readthedocs.io/) | The **SQL panel** shows every query for a request, flags duplicates, and lets you spot the tell-tale repeated `SELECT ... WHERE id = ?`. |
| `django.db.connection.queries` | With `DEBUG=True`, a list of every SQL statement run on the default connection — inspect `len(connection.queries)` before/after a block. |
| [`assertNumQueries`](https://docs.djangoproject.com/en/5.2/topics/testing/tools/#django.test.TransactionTestCase.assertNumQueries) | Pins the query count in a test so a regression that reintroduces N+1 fails CI. |

```python
# Pin the fix in a test so it can't regress:
from django.test import TestCase

class OrderListQueryTests(TestCase):
    def test_list_is_constant_queries(self):
        OrderFactory.create_batch(50)
        with self.assertNumQueries(2):     # 1 orders + 1 items prefetch
            list(Order.objects
                 .select_related('customer')
                 .prefetch_related('items'))
```

```python
# Ad-hoc measurement in a shell / view:
from django.db import connection, reset_queries
reset_queries()
list(Order.objects.select_related('customer'))
print(len(connection.queries))            # requires settings.DEBUG = True
```

`assertNumQueries` works regardless of `DEBUG`; `connection.queries` only records
when `DEBUG=True` (or under a `CaptureQueriesContext`).

---

## Gotchas & version notes

**Counting: `.count()` vs `len(qs)` vs `.exists()`.** These are not
interchangeable:

| Call | SQL | Loads rows into Python? | Use when |
|---|---|---|---|
| `qs.count()` | `SELECT COUNT(*)` | No | You only need the number |
| `len(qs)` | `SELECT *` | Yes (whole result set) | You will also iterate `qs` anyway (evaluates + caches) |
| `qs.exists()` | `SELECT 1 ... LIMIT 1` | No | You only need a yes/no |

Calling `qs.count()` and then iterating `qs` runs two queries; if you need both
the count and the rows, evaluate once (`objs = list(qs)`) and use `len(objs)`.

**Prefetch cache invalidation.** Once a relation is prefetched,
`order.items.all()` is served from cache — but **re-filtering the manager
re-queries the database and defeats the prefetch**:

```python
qs = Order.objects.prefetch_related('items')
for order in qs:
    order.items.all()                      # cached, no query  ✅
    order.items.filter(backordered=True)   # NEW query per order — N+1 is back ❌
```

Filter *inside* a `Prefetch` object so the filtered set is what gets cached:

```python
from django.db.models import Prefetch
qs = Order.objects.prefetch_related(
    Prefetch('items',
             queryset=Item.objects.filter(backordered=True),
             to_attr='backordered_items')
)
# order.backordered_items is a cached list — filter/order happened in the prefetch
```

Any `.filter()`, `.exclude()`, `.order_by()`, or `.all()` with different
arguments on a prefetched relation bypasses the cache.

**`select_related` cannot span reverse FK or M2M.** It only follows to-one
relations (`ForeignKey`, `OneToOneField`) in the forward direction (and reverse
`OneToOneField`). Passing a reverse FK or `ManyToManyField` raises
`FieldError` — use `prefetch_related` for those.

**`only()`/`defer()` interact with `select_related`.** Deferred fields on a
`select_related` join re-query when accessed, silently reintroducing per-row
queries; whitelist the joined columns you need with `only('customer__name')`.

**Version note.** The behaviors above are stable across modern Django (2.2 LTS
through 5.2). `Prefetch` (with `to_attr`), nested `__` prefetch lookups, and
`Count`/`Exists` annotations have all been available since well before 2.2, so
these fixes apply to essentially any supported Django version. Doc links target
[Django 5.2](https://docs.djangoproject.com/en/5.2/); swap the version segment in
the URL for your release.
