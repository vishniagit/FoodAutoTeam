"""Products with missing data and what to put there: a barcode from the
marketplace card, a category and brand from the product with the most similar
name. A person checks the suggestion and saves it."""
import re
from sqlalchemy import func, select
from ..models import SKU
from ..marketplace_work_models import MarketplaceOffer as Offer
from .assortment import DEMO_CODES

EMPTY_CATEGORY = ('', 'Без категории')


def ean_ok(value):
    if len(value) != 13 or not value.isascii() or not value.isdigit(): return False
    return (-sum(int(d)*(1 if i % 2 == 0 else 3) for i, d in enumerate(value[:12]))) % 10 == int(value[-1])


def stems(name):
    # Word beginnings, so «печенья» and «печенье» match.
    return {w[:5] for w in re.findall(r'[0-9a-zа-яё]+', name.lower()) if len(w) >= 3 and not w.isdigit()}


def similar(sku, pool):
    """The product whose name shares the most words with this one, at least two."""
    own, best, score = stems(sku.name), None, 0.0
    for other in pool:
        if other.id == sku.id: continue
        common = own & stems(other.name)
        if len(common) < 2: continue
        value = len(common)/len(own | stems(other.name))
        if value > score: best, score = other, value
    return best


def missing(sku):
    return [k for k, empty in (('ean', not sku.ean), ('category', sku.category in EMPTY_CATEGORY), ('brand', not sku.brand)) if empty]


def listing(db, user):
    tenant = user['tenant_id']
    skus = [s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived').order_by(SKU.name)) if s.code not in DEMO_CODES]
    used = {s.ean for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.ean.is_not(None)))}
    barcodes = {}
    for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None))):
        barcodes.setdefault(o.sku_id, set()).update(str(b) for b in o.barcodes)
    filled = [s for s in skus if s.category not in EMPTY_CATEGORY and s.brand]
    items = []
    for s in skus:
        gaps = missing(s)
        if not gaps: continue
        suggest = {}
        # Codes starting with 2 are the marketplace's own, not the maker's EAN.
        found = sorted(b for b in barcodes.get(s.id, ()) if ean_ok(b) and not b.startswith('2') and b not in used)
        if 'ean' in gaps and len(found) == 1: suggest['ean'] = {'value': found[0], 'why': 'штрихкод из карточки площадки'}
        like = similar(s, filled) if {'category', 'brand'} & set(gaps) else None
        if like:
            why = f'как у «{like.name}»'
            if 'category' in gaps: suggest['category'] = {'value': like.category, 'why': why}
            if 'brand' in gaps: suggest['brand'] = {'value': like.brand, 'why': why}
        items.append({'id': s.id, 'code': s.code, 'name': s.name, 'version': s.version, 'ean': s.ean or '',
                      'category': '' if s.category in EMPTY_CATEGORY else s.category, 'brand': s.brand or '', 'missing': gaps, 'suggest': suggest})
    count = lambda field: sorted({getattr(s, field) for s in filled}, key=lambda v: (-sum(1 for s in filled if getattr(s, field) == v), v))
    return {'items': items, 'categories': count('category'), 'brands': count('brand')}


def fill(db, user, sku_id, version, values):
    """Set the given barcode, category and brand; empty values are left as they are."""
    from fastapi import HTTPException
    from .operations import claim
    from .audit import log
    from ..domains.catalog import invalidate_approvals
    tenant = user['tenant_id']
    sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == sku_id).with_for_update())
    if not sku: raise HTTPException(404, 'Товар не найден')
    if sku.version != version: raise HTTPException(409, 'Товар изменился. Обновите страницу')
    values = {k: v.strip() for k, v in values.items() if v and v.strip()}
    if 'ean' in values:
        if not ean_ok(values['ean']): raise HTTPException(422, 'Штрихкод EAN-13: 13 цифр с верной контрольной цифрой')
        if db.scalar(select(SKU.code).where(SKU.tenant_id == tenant, SKU.ean == values['ean'], SKU.id != sku.id)):
            raise HTTPException(422, 'Этот штрихкод уже у другого товара')
    if len(values.get('category', 'ok')) < 2: raise HTTPException(422, 'Категория — не короче 2 символов')
    changes = {k: {'before': getattr(sku, k), 'after': v} for k, v in values.items() if getattr(sku, k) != v}
    if changes:
        claim(db, sku, version)
        for k, v in values.items(): setattr(sku, k, v)
        invalidate_approvals(db, sku, user)
        log(db, user, 'catalog.updated', {'id': sku.id, 'changes': changes})
    return {'id': sku.id, 'version': sku.version, 'changed': sorted(changes)}


def fill_many(db, user, ids, values):
    """The same category or brand for several products, each logged on its own."""
    from fastapi import HTTPException
    values = {k: v.strip() for k, v in values.items() if v and v.strip()}
    if not values: raise HTTPException(422, 'Укажите категорию или бренд')
    changed = 0
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids)).order_by(SKU.id).with_for_update()):
        changed += bool(fill(db, user, sku.id, sku.version, values)['changed'])
    return {'changed': changed, 'found': db.scalar(select(func.count()).select_from(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids)))}


def archive_many(db, user, ids, restore=False):
    """Products out of work into the archive, or back as drafts: a draft becomes
    a working product through approval, as in the catalog."""
    from .operations import claim
    from .audit import log
    from ..domains.catalog import invalidate_approvals
    changed = 0
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids)).order_by(SKU.id).with_for_update()):
        if (sku.status == 'archived') != restore: continue
        claim(db, sku, sku.version)
        if restore:
            sku.status = 'draft'
            log(db, user, 'catalog.restored', {'id': sku.id, 'code': sku.code})
        else:
            sku.status = 'archived'
            invalidate_approvals(db, sku, user)
            cancelled, stopped = settle_tasks(db, user, sku)
            log(db, user, 'catalog.archived', {'id': sku.id, 'code': sku.code, 'tasks_cancelled': cancelled, 'schedules_stopped': stopped})
        changed += 1
    return {'changed': changed}


def settle_tasks(db, user, sku):
    """A product out of work: rules no longer look at it, so their open tasks about it
    would never close; they are cancelled. Repeating tasks about it stop. Tasks people
    set by hand stay for them to close."""
    from ..models import Task
    from ..workspace_v2_models import WorkspaceTaskSchedule as Schedule
    from .tasks_v2 import for_product
    from .task_transitions import change_status
    # A system sweep over this product's automatic tasks, not the person's view: drop the
    # sealed per-request access context, it is bound to the person's own roles (XF3).
    system = {k: v for k, v in user.items() if k not in ('_access_context', 'permissions')} | {'roles': ['head']}
    ids = [t['id'] for t in for_product(db, system, sku.id, shown=0)['open'] if t['automatic']]
    cancelled = 0
    for task in db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'], Task.id.in_(ids)).with_for_update()):
        change_status(db, task, task.version, 'cancelled', mode='domain_condition', source_kind='condition.product_archived')
        cancelled += 1
    stopped = 0
    for s in db.scalars(select(Schedule).where(Schedule.tenant_id == user['tenant_id'], Schedule.sku_id == sku.id, Schedule.active.is_(True))):
        s.active, s.version = False, s.version+1
        stopped += 1
    return cancelled, stopped
