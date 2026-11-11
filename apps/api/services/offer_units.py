"""One meaning of a confirmed conversion from marketplace offers to product units."""


def confirmed_factor(offer):
    value = getattr(offer, 'unit_factor', None)
    return value if value is not None and value > 0 and getattr(offer, 'confirmed_by', None) else None


def add_known(current, value):
    """Unknown components cannot become a complete total."""
    return current + value if current is not None and value is not None else None


def quality(sku_id, confirmed=True):
    return {'unit_factor_confirmed': confirmed,
            'quality': 'confirmed' if confirmed else 'unit_factor_unknown',
            'next_action': None if confirmed else {'label': 'Проверить комплектацию', 'href': f'/products/{sku_id}/channels'}}
