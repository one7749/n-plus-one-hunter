"""
SLOW — a realistic Django/DRF order list riddled with N+1 queries.

Scenario: list orders for an account dashboard. For every order we show the
customer's name, how many line items it has, and a preview of each line item.

Models (for reference — see fast.py for the indexed version):

    class Customer(models.Model):
        name = models.CharField(max_length=200)

    class Order(models.Model):
        number   = models.CharField(max_length=20)
        customer = models.ForeignKey(Customer, on_delete=models.CASCADE,
                                     related_name='orders')

    class Item(models.Model):
        order   = models.ForeignKey(Order, on_delete=models.CASCADE,
                                    related_name='items')
        product = models.CharField(max_length=200)
        qty     = models.PositiveIntegerField()

The whole file is written to be copy-readable and to serve as a test corpus for
an N+1 detector: every offending line is marked with the query it triggers.
"""

from rest_framework import serializers, viewsets


# ---------------------------------------------------------------------------
# Serializer — looks innocent, but each method runs ONCE PER ORDER in the list.
# ---------------------------------------------------------------------------
class OrderSerializer(serializers.Serializer):
    number = serializers.CharField()
    customer_name = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()

    def get_customer_name(self, order):
        # order.customer is a lazy ForeignKey. First access on each order fires
        # a SELECT on the customer table.
        #   ==> +1 query PER ORDER   (N queries)
        return order.customer.name

    def get_item_count(self, order):
        # .count() is a separate SELECT COUNT(*) executed for every order.
        #   ==> +1 query PER ORDER   (N queries)
        return order.items.count()

    def get_items(self, order):
        # order.items.all() is a reverse-FK query, evaluated fresh per order.
        #   ==> +1 query PER ORDER   (N queries)
        # Then reading item.product/.qty is served from that queryset's own
        # cache, so the inner loop itself adds no extra queries here — but if we
        # touched a *further* relation (e.g. item.product.category) it would be
        # another N*M layer. See fast.py for how the nested case is handled.
        previews = []
        for item in order.items.all():
            previews.append(f"{item.qty}x {item.product}")
        return previews


# ---------------------------------------------------------------------------
# ViewSet — THE BUG LIVES HERE: queryset does no eager loading.
# ---------------------------------------------------------------------------
class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer

    # Order.objects.all() loads only the order rows. Every relation the
    # serializer touches is resolved lazily, per row.
    queryset = None  # set in get_queryset so the cost is explicit below

    def get_queryset(self):
        # 1 query to fetch the N orders...
        return Order.objects.all()  # noqa: F821  (Order imported in real app)


# ---------------------------------------------------------------------------
# Total query cost for a page of N orders with M items each:
#
#     1                      -- fetch the list of orders
#   + N   (customer_name)    -- one SELECT customer per order
#   + N   (item_count)       -- one SELECT COUNT(*) per order
#   + N   (items list)       -- one SELECT items per order
#   ------------------------------------------------------------------
#   = 1 + 3N queries
#
# If get_items also walked item.product.category, add another N*M layer,
# giving the 1 + N + N + N*M shape described in the skill's risk catalog.
#
# For a 100-order page that is 301 queries — almost all of them redundant.
# fast.py collapses this to a small constant. Every commented "+N" / "+N*M"
# line above is exactly what an N+1 detector should flag.
# ---------------------------------------------------------------------------
