"""Food information by product: composition, allergens, nutrition per 100 g,
weight, shelf life, storage and manufacturer, and what is still missing.
Writes go through /food-specs/{sku}."""
from decimal import Decimal
from sqlalchemy import select
from ..models import SKU
from ..food_models import FoodSpecification as Spec
from ..security import permissions
from ..domains.food_specs import REQUIRED

NAMES = {'ingredients': 'состав', 'allergens': 'аллергены', 'energy_kcal': 'энергия', 'protein_g': 'белки', 'fat_g': 'жиры', 'carbs_g': 'углеводы',
         'net_weight_g': 'вес', 'shelf_life_days': 'срок годности', 'storage': 'условия хранения', 'manufacturer_name': 'производитель',
         'manufacturer_address': 'адрес производителя', 'facts_confirmed': 'подтверждение'}
FIELDS = ('ingredients', 'allergens', 'energy_kcal', 'protein_g', 'fat_g', 'carbs_g', 'net_weight_g', 'shelf_life_days', 'storage',
          'manufacturer_name', 'manufacturer_address', 'source_note', 'facts_confirmed')


def energy_gap(row):
    """Share by which stated energy differs from 4·protein + 9·fat + 4·carbs; None when not all are known."""
    values = [getattr(row, k) for k in ('energy_kcal', 'protein_g', 'fat_g', 'carbs_g')]
    if any(v is None for v in values): return None
    stated, p, f, c = (Decimal(v) for v in values)
    counted = 4*p+9*f+4*c
    if counted == 0: return None
    return float(round(abs(stated-counted)/counted*100))


def listing(db, user):
    tenant = user['tenant_id']
    specs = {s.sku_id: s for s in db.scalars(select(Spec).where(Spec.tenant_id == tenant))}
    items = []
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived').order_by(SKU.name)):
        row = specs.get(sku.id)
        values = {k: (str(getattr(row, k)) if isinstance(getattr(row, k), Decimal) else getattr(row, k)) if row else (False if k == 'facts_confirmed' else None) for k in FIELDS}
        missing = [k for k in REQUIRED if values[k] is None or (k == 'facts_confirmed' and not values[k])]
        gap = energy_gap(row) if row else None
        state = 'empty' if not row or len(missing) == len(REQUIRED) else 'complete' if not missing else 'unconfirmed' if missing == ['facts_confirmed'] else 'partial'
        items.append({'sku_id': sku.id, 'name': sku.name, 'code': sku.code, 'category': sku.category, 'version': row.version if row else 0, 'state': state,
                      'missing': missing, 'missing_names': [NAMES[k] for k in missing], 'energy_gap': gap, **values})
    rank = {'partial': 0, 'unconfirmed': 1, 'empty': 2, 'complete': 3}
    items.sort(key=lambda i: (rank[i['state']], i['name'].casefold()))
    return {'items': items, 'summary': {k: sum(i['state'] == k for i in items) for k in rank},
            'allergens': sorted({a for i in items for a in (i['allergens'] or [])}, key=str.casefold),
            'can': {'write': 'catalog.write' in permissions(user)}}
