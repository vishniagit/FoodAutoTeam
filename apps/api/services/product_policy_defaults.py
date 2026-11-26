"""Capture company defaults when a product first enters the catalog."""
from decimal import Decimal

from . import calc_settings

FIELDS = tuple(key.removeprefix('new_product.') for key in calc_settings.PARAMETERS if key.startswith('new_product.'))


def initialize(db, sku):
    if sku.policy_defaults is None:
        # Persist JSON-compatible values so the product keeps its original
        # defaults even if its price corridor is filled in much later.
        defaults = {field: calc_settings.get(db, sku.tenant_id, f'new_product.{field}') for field in FIELDS}
        sku.policy_defaults = {field: str(value) if isinstance(value, Decimal) else value
                               for field, value in defaults.items()}
    return sku
