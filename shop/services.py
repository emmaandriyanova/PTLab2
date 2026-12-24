from django.db import transaction
from django.db.models import F

from .models import Product, Purchase


class OutOfStock(Exception):
    """There are no units available for this purchase."""


@transaction.atomic
def purchase_one(product_id, *, person, address):
    """Record a purchase and decrement the stock as one transaction."""
    updated = Product.objects.filter(pk=product_id, stock__gt=0).update(
        stock=F("stock") - 1
    )
    if not updated:
        raise OutOfStock("Товар закончился.")
    return Purchase.objects.create(
        product_id=product_id, person=person, address=address
    )
