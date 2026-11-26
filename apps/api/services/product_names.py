"""Catalog names for product read models, with an explicit fallback for unlinked cards."""
from sqlalchemy import select

from ..models import SKU

UNLINKED = 'не связан с товаром'


def display(catalog_name, *card_names):
    if catalog_name:
        return catalog_name
    title = next((value.strip() for value in card_names if isinstance(value, str) and value.strip()), '')
    if not title:
        return 'Не связан с товаром'
    return title if title.endswith(f' · {UNLINKED}') else f'{title} · {UNLINKED}'


def catalog_names(db, tenant, ids):
    ids = {identity for identity in ids if identity}
    return dict(db.execute(select(SKU.id, SKU.name).where(SKU.tenant_id == tenant, SKU.id.in_(ids))).all()) if ids else {}


def fact_title(raw):
    details = raw.get('productDetails') or {}
    return ((details.get('productName') if isinstance(details, dict) else None) or
            raw.get('productName') or raw.get('offerName') or raw.get('title') or raw.get('name') or raw.get('subject'))
