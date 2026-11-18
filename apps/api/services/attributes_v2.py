"""Handling notes by product: dispatch lead time, pack and pallet sizes, fragile
handling and notes for the designer and positioning. Each field has an owner
role and a source. Writes go through /sku-attributes/{sku}/attributes/{key}."""
from ..security import effective_roles
from sqlalchemy import select
from ..models import SKU
from ..sku_attribute_models import SKUAttribute as Attribute
from .sku_attributes import KEYS, SOURCES

NAMES = {'package_length_mm': 'Длина упаковки, мм', 'package_width_mm': 'Ширина упаковки, мм', 'package_height_mm': 'Высота упаковки, мм', 'package_weight_g': 'Масса брутто, г', 'dispatch_lead_days': 'Подготовка к отправке, дней', 'sale_pack_units': 'Штук в продаваемом комплекте', 'pallet_capacity_units': 'Штук на паллете',
         'fragile_handling': 'Хрупкий товар', 'handling_note': 'Как обращаться с товаром', 'visual_brief': 'Для дизайнера', 'positioning_note': 'Позиционирование'}


def listing(db, user):
    tenant, roles = user['tenant_id'], effective_roles(user)
    rows = {}
    for a in db.scalars(select(Attribute).where(Attribute.tenant_id == tenant)):
        rows.setdefault(a.sku_id, {})[a.key] = a
    items = []
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived').order_by(SKU.name)):
        own = rows.get(sku.id, {})
        values = {k: {'value': a.value, 'version': a.version, 'source_kind': a.source_kind, 'source': SOURCES.get(a.source_kind, a.source_kind), 'source_ref': a.source_ref,
                      'effective_on': a.effective_on.isoformat(), 'stale': a.sku_version != sku.version} for k, a in own.items() if k in KEYS}
        stale = [k for k, v in values.items() if v['stale']]
        state = 'empty' if not values else 'stale' if stale else 'filled'
        items.append({'sku_id': sku.id, 'sku_version': sku.version, 'name': sku.name, 'code': sku.code, 'category': sku.category, 'state': state,
                      'filled': len(values), 'stale': stale, 'values': values})
    rank = {'stale': 0, 'filled': 1, 'empty': 2}
    items.sort(key=lambda i: (rank[i['state']], i['name'].casefold()))
    return {'items': items, 'summary': {k: sum(i['state'] == k for i in items) for k in rank},
            'keys': [{'key': k, 'label': NAMES[k], 'type': c['value_type'], 'owner_role': c['owner_role'], 'min': c.get('min'), 'max': c.get('max'),
                      'may_write': bool(roles & {c['owner_role'], 'head', 'admin'})} for k, c in KEYS.items()],
            'sources': [{'code': k, 'label': v} for k, v in SOURCES.items()]}
