"""What needs attention in each product, for the registry badges, views and
counts: open rule problems (tasks), probable duplicates and missing data."""
from sqlalchemy import select
from ..models import SKU
from ..marketplace_work_models import MarketplaceOffer as Offer
from ..security import permissions
from .assortment import DEMO_CODES
from .offer_units import confirmed_factor

GAPS = {'data': ('Не хватает данных', 'neutral'), 'cost': ('Нет себестоимости', 'neutral')}


def kinds():
    from .tasks_v2 import KINDS as PROBLEMS
    return {**PROBLEMS, 'duplicate': ('Возможный дубль', 'neutral'), **GAPS}


def gaps(db, user):
    """Product id → missing data: what a person fills in the product card."""
    tenant, finance = user['tenant_id'], 'finance.read' in permissions(user)
    unconfirmed = {o.sku_id for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None))) if confirmed_factor(o) is None}
    result = {}
    for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status.not_in(('paused', 'archived')))):
        if s.code in DEMO_CODES: continue
        missing = [label for label, empty in (('штрихкод', not s.ean), ('категория', s.category in ('', 'Без категории')), ('бренд', not s.brand),
                                              ('упаковка в карточке площадки', s.id in unconfirmed)) if empty]
        flags = []
        if missing: flags.append({'key': 'data', 'label': GAPS['data'][0], 'tone': GAPS['data'][1], 'count': len(missing), 'detail': 'нет: '+', '.join(missing)})
        if finance and not s.cost: flags.append({'key': 'cost', 'label': GAPS['cost'][0], 'tone': GAPS['cost'][1], 'count': 1, 'detail': 'без неё нет прибыли по товару'})
        if flags: result[s.id] = flags
    return result


def flags(db, user):
    """Product id → its flags, in the order of kinds()."""
    from .tasks_v2 import problems
    from .duplicates_v2 import flags as twins
    result = problems(db, user) if 'tasks.read' in permissions(user) else {}
    for sku_id, others in twins(db, user).items():
        result.setdefault(sku_id, []).append({'key': 'duplicate', 'label': 'Возможный дубль', 'tone': 'neutral', 'count': len(others),
                                              'detail': 'похож на: '+', '.join(o['name'] for o in others)})
    for sku_id, missing in gaps(db, user).items():
        result.setdefault(sku_id, []).extend(missing)
    return result


def counts(db, user, status):
    found = flags(db, user)
    query = select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(list(found)), SKU.is_component.is_(False))
    if status: query = query.where(SKU.status == status)
    ids = set(db.scalars(query))
    # Missing data is a to-do list of its own, not a reason a product «needs attention».
    urgent = {i for i in ids if any(f['key'] not in GAPS for f in found[i])}
    items = [{'key': k, 'label': label, 'tone': tone, 'count': sum(1 for i in ids if any(f['key'] == k for f in found[i]))} for k, (label, tone) in kinds().items()]
    return {'total': len(urgent), 'kinds': [k for k in items if k['count']]}
