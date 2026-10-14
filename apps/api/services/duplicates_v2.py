"""Products that are probably one item imported twice: an archived copy named
like a working product, the same name, or a shared barcode. A person merges
them: the copy's marketplace offers move to the working product (their sales
follow, since sales are counted through offers) and the copy stays archived."""
import re
from itertools import combinations
from sqlalchemy import select
from ..models import SKU
from ..marketplace_work_models import MarketplaceOffer as Offer
from .assortment import DEMO_CODES


def norm(name):
    return re.sub(r'[^0-9a-zа-яё]', '', name.lower())


def candidates(db, user):
    tenant = user['tenant_id']
    skus = [s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant)) if s.code not in DEMO_CODES]
    offers = {}
    for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.is_not(None))):
        offers.setdefault(o.sku_id, []).append(o)
    barcodes = {s.id: {str(b) for o in offers.get(s.id, []) for b in o.barcodes} | ({s.ean} if s.ean else set()) for s in skus}
    pairs = []
    for a, b in combinations(skus, 2):
        if a.status == 'archived' and b.status == 'archived': continue
        # An archived product without offers has nothing left to merge (already merged).
        if any(s.status == 'archived' and not offers.get(s.id) for s in (a, b)): continue
        na, nb = norm(a.name), norm(b.name)
        reasons = []
        if barcodes[a.id] & barcodes[b.id]: reasons.append('общий штрихкод')
        if na and na == nb: reasons.append('одинаковое название')
        elif min(len(na), len(nb)) >= 8 and (na in nb or nb in na) and 'archived' in (a.status, b.status):
            reasons.append('название архивного товара входит в название рабочего')
        if not reasons: continue
        # The working product stays; between two working ones, the one with more offers.
        target, source = sorted((a, b), key=lambda s: (s.status != 'archived', len(offers.get(s.id, [])), s.code.isdigit()), reverse=True)
        pairs.append({'target': view(target, offers), 'source': view(source, offers), 'reasons': reasons})
    return pairs


def view(sku, offers):
    return {'id': sku.id, 'code': sku.code, 'name': sku.name, 'status': sku.status, 'version': sku.version,
            'offers': [{'id': o.id, 'article': o.article, 'external_sku': o.external_sku} for o in offers.get(sku.id, [])]}


def flags(db, user):
    """Product id → the products it probably duplicates."""
    result = {}
    for p in candidates(db, user):
        result.setdefault(p['target']['id'], []).append(p['source'])
        result.setdefault(p['source']['id'], []).append(p['target'])
    return result


def merge(db, user, source_id, target_id, source_version, target_version):
    from fastapi import HTTPException
    from .operations import claim
    from .audit import log
    tenant = user['tenant_id']
    if source_id == target_id: raise HTTPException(422, 'Выберите два разных товара')
    source = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == source_id).with_for_update())
    target = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == target_id).with_for_update())
    if not source or not target: raise HTTPException(404, 'Товар не найден')
    if target.status == 'archived': raise HTTPException(422, 'Объединять можно только в рабочий товар')
    if source.version != source_version or target.version != target_version: raise HTTPException(409, 'Товар изменился. Обновите страницу')
    moved = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id == source.id).with_for_update()))
    for offer in moved:
        claim(db, offer, offer.version)
        offer.sku_id, offer.confirmed_by = target.id, user['id']
    claim(db, source, source_version)
    source.status = 'archived'
    from .fill_v2 import settle_tasks
    settle_tasks(db, user, source)
    claim(db, target, target_version)
    log(db, user, 'assortment.products_merged', {'source_id': source.id, 'source_code': source.code, 'target_id': target.id,
                                                 'target_code': target.code, 'offers': [o.id for o in moved]})
    return {'moved': len(moved), 'target_id': target.id}
