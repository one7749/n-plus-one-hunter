"""
FAST — the same order list, rewritten to a bounded, constant number of queries.

The serializer barely changes; the entire fix lives in the ViewSet's queryset.
That is the golden rule: the ViewSet owns eager-loading, the serializer reads.

    1 + 3N  queries  (slow.py)   ->   3 queries  (this file), independent of N

Models — note the indexes added for the prefetch/filter paths:

    class Customer(models.Model):
        name = models.CharField(max_length=200)

    class Order(models.Model):
        number   = models.CharField(max_length=20)
        customer = models.ForeignKey(
            Customer, on_delete=models.CASCADE, related_name='orders',
        )
        # A ForeignKey is indexed by default, so order.customer_id is covered.

    class Item(models.Model):
        order = models.ForeignKey(
            Order, on_delete=models.CASCADE, related_name='items',
        )
        # This FK's column (item.order_id) is indexed by default. That index is
        # what makes the prefetch's `WHERE order_id IN (...)` fast; without it
        # the query COUNT would be right but each prefetch would seq-scan.
        product = models.CharField(max_length=200)
        qty     = models.PositiveIntegerField()

        class Meta:
            indexes = [
                # Only needed if you also FILTER/ORDER the prefetched items,
                # e.g. Prefetch('items', Item.objects.filter(qty__gt=0)).
                models.Index(fields=['order']),
            ]
"""

from django.db.models import Count
from rest_framework import serializers, viewsets


# ---------------------------------------------------------------------------
# Serializer — identical shape, but now it only READS precomputed data.
# ---------------------------------------------------------------------------
class OrderSerializer(serializers.Serializer):
    number = serializers.CharField()
    customer_name = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()

    def get_customer_name(self, order):
        # order.customer was populated by the JOIN from select_related('customer').
        #   ==> 0 extra queries
        return order.customer.name

    def get_item_count(self, order):
        # num_items comes from annotate(Count('items')) on the queryset.
        # NOT order.items.count() — that would re-query per row.
        #   ==> 0 extra queries
        return order.num_items

    def get_items(self, order):
        # order.items.all() is served from the prefetch cache filled by
        # prefetch_related('items'). Calling .all() (no new args) hits the cache;
        # calling .filter(...) here instead would bypass it and re-introduce N+1.
        #   ==> 0 extra queries
        return [f"{item.qty}x {item.product}" for item in order.items.all()]


# ---------------------------------------------------------------------------
# ViewSet — the fix. Three tools, three roles:
#   select_related  -> to-one FK  (customer)      folded into the main query
#   prefetch_related-> to-many    (items)         one extra query, joined in Python
#   annotate/Count  -> per-row aggregate          computed in the main query
# ---------------------------------------------------------------------------
class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer

    def get_queryset(self):
        return (
            Order.objects                            # noqa: F821 (imported in real app)
            .select_related('customer')              # query 1 carries customer.*
            .prefetch_related('items')               # query 2: items IN (order ids)
            .annotate(num_items=Count('items'))      # count computed in query 1
        )


# ---------------------------------------------------------------------------
# Total query cost for a page of N orders with M items each:
#
#     1   -- SELECT order JOIN customer, with COUNT(items) annotated
#           (select_related + annotate both ride the main query)
#   + 1   -- SELECT item WHERE order_id IN (...)   (the single prefetch)
#   ------------------------------------------------------------------
#   = 2 queries, regardless of N or M
#
# (Add one more query per extra prefetch layer. For items-with-a-relation, e.g.
# prefetch_related('items__product'), it becomes 3 — still constant in N.)
#
# For a 100-order page: 2 queries instead of 301.
#
# Pin it so it can't regress:
#
#     from django.test import TestCase
#     class OrderListQueryTests(TestCase):
#         def test_constant_queries(self):
#             OrderFactory.create_batch(50)
#             with self.assertNumQueries(2):
#                 list(OrderViewSet().get_queryset())
#
# Pagination note: select_related/prefetch_related are lazy and slice-safe, so
# wrapping this queryset in a Paginator runs the JOIN and the IN(...) prefetch
# against only the current page's rows — the 2-query cost holds per page.
# ---------------------------------------------------------------------------
