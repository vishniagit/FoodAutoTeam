"""Resolve durable catalog identities across changes to the human-facing code."""
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import case, or_, select
from sqlalchemy.exc import IntegrityError

from ..catalog_matrix_models import SKUCodeAlias
from ..models import Audit, SKU, now
from .audit import log
from .catalog_code_reservation import canonical_code, guard_codes, lock_codes, writer_lease
from .search import contains_text


def lookup_key(code):
    return str(code or '').strip().upper()


def resolver(db, tenant, skus=None):
    """Batch form of resolve for file imports and snapshot reconciliation."""
    if skus is None:
        skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant)))
    by_id = {sku.id: sku for sku in skus}
    current = {lookup_key(sku.code): sku for sku in skus}
    previous = {alias.code: by_id[alias.sku_id] for alias in db.scalars(
        select(SKUCodeAlias).where(SKUCodeAlias.tenant_id == tenant)) if alias.sku_id in by_id}
    return current, previous


def resolve(db, tenant, code):
    key = lookup_key(code)
    if not key:
        return None
    sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.code == key))
    if sku is None:
        current, previous = resolver(db, tenant)
        sku = current.get(key) or previous.get(key)
    return sku


def search_condition(db, tenant, q):
    aliases = select(SKUCodeAlias.sku_id).where(SKUCodeAlias.tenant_id == tenant, SKUCodeAlias.sku_id == SKU.id)
    key = lookup_key(q)
    exact = or_(SKU.id == q, SKU.code == key, aliases.where(SKUCodeAlias.code == key).exists())
    partial = aliases.where(contains_text(db, (SKUCodeAlias.code,), q)).exists()
    return or_(exact, contains_text(db, (SKU.id, SKU.code, SKU.name), q), partial), case((exact, 0), else_=1)


def remember(db, user, sku, before, source):
    key = lookup_key(before)
    alias = db.get(SKUCodeAlias, (user['tenant_id'], key))
    if alias is None:
        db.add(SKUCodeAlias(tenant_id=user['tenant_id'], sku_id=sku.id, code=key,
                            replaced_at=now(), replaced_by=user['id'], source=source))


def change_many(db, user, changes):
    """Plan tuples contain (id, expected version, next code, reason, audit context)."""
    if not changes:
        return {}
    tenant = user['tenant_id']
    writer_lease(db)
    ids = [item[0] for item in changes]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, 'Для товара выбрано несколько новых кодов')
    originals = dict(db.execute(select(SKU.id, SKU.code).where(SKU.tenant_id == tenant, SKU.id.in_(ids))).all())
    if len(originals) != len(ids):
        raise HTTPException(404, 'Товар не найден')
    destinations = {identity: canonical_code(code) for identity, _, code, _, _ in changes}
    if len(set(destinations.values())) != len(destinations):
        raise HTTPException(422, 'Несколько товаров претендуют на один код')
    lock_codes(db, tenant, sorted({lookup_key(code) for code in originals.values()} | set(destinations.values())))
    rows = {sku.id: sku for sku in db.scalars(select(SKU).where(
        SKU.tenant_id == tenant, SKU.id.in_(ids)).order_by(SKU.id).with_for_update().execution_options(populate_existing=True))}
    current, _ = resolver(db, tenant)
    for identity, version, _, _, _ in changes:
        row = rows.get(identity)
        if not row or row.code != originals[identity] or row.version != version:
            raise HTTPException(409, 'Товар изменился. Обновите данные')
        target = destinations[identity]
        guard_codes(db, tenant, [target], existing_sku_id=identity)
        owner = current.get(target)
        if owner and owner.id != identity and (owner.id not in destinations or destinations[owner.id] == target):
            raise HTTPException(409, f'Код уже у товара {owner.code} · {owner.name} ({owner.id})')

    changed = [identity for identity in ids if rows[identity].code != destinations[identity]]
    # Flush only interim codes to permit exchanges under the unique constraint.
    for identity in changed:
        if lookup_key(originals[identity]) in destinations.values():
            rows[identity].code = 'MX-TMP-' + uuid4().hex.upper()
    db.flush()
    for identity, _, _, reason, context in changes:
        if identity not in changed:
            continue
        row, before, after = rows[identity], originals[identity], destinations[identity]
        row.code, row.version = after, row.version + 1
        alias = db.get(SKUCodeAlias, (tenant, after))
        if alias is not None and alias.sku_id == identity:
            db.delete(alias)
        transferred = lookup_key(before) in destinations.values() and lookup_key(before) != after
        if not transferred and lookup_key(before) != after:
            remember(db, user, row, before, context['source'])
        log(db, user, 'catalog.updated', {
            'id': identity, 'changes': {'code': {'before': before, 'after': after}},
            'reason': reason, 'previous_code_transferred': transferred, **context,
        })
    db.flush()
    return rows


def release(db, user, identity, code, reason):
    tenant, key = user['tenant_id'], canonical_code(code)
    lock_codes(db, tenant, [key])
    alias = db.get(SKUCodeAlias, (tenant, key))
    if alias is None or alias.sku_id != identity:
        raise HTTPException(404, 'Старый код не найден у этого товара')
    db.delete(alias)
    log(db, user, 'catalog.code_released', {'id': identity, 'code': key, 'reason': reason, 'source': 'catalog_code'})


def history(db, tenant, identity):
    events = db.scalars(select(Audit).where(Audit.tenant_id == tenant, or_(
        (Audit.action.in_(('catalog.updated', 'catalog.code_released')) & or_(
            Audit.detail['id'].as_string() == identity, Audit.detail['sku_id'].as_string() == identity)),
        (Audit.action.in_(('marketplace.offer_linked', 'marketplace.offer_unlinked', 'sku.bundle_updated')) &
         or_(Audit.detail['sku_id'].as_string() == identity, Audit.detail['before_sku_id'].as_string() == identity)),
        ((Audit.action == 'fulfillment.decision') & or_(
            Audit.detail['after']['proposal']['sku_id'].as_string() == identity,
            Audit.detail['before']['proposal']['sku_id'].as_string() == identity)),
    )).order_by(Audit.created_at.desc(), Audit.id.desc()))
    result = []
    for event in events:
        details = event.detail
        if event.action == 'catalog.updated':
            change = (details.get('changes') or {}).get('code')
            if not isinstance(change, dict):
                continue
            summary = f"{change.get('before')} → {change.get('after')}"
        elif event.action == 'catalog.code_released':
            summary = str(details.get('code', ''))
        elif event.action.startswith('marketplace.'):
            summary = str(details.get('offer_id', ''))
        else:
            summary = 'Состав набора' if details.get('kind', 'kit') == 'kit' else 'Артикул фулфилмента'
        result.append({'id': event.id, 'at': event.created_at, 'action': event.action, 'actor': event.actor,
                       'summary': summary,
                       'reason': details.get('reason') if isinstance(details.get('reason'), str) else None,
                       'source': details.get('source') if isinstance(details.get('source'), str) else None})
        if len(result) == 100:
            break
    return result


def backfill_from_audit(db, tenant):
    """Stage reservations from the latest event for each code; caller owns commit."""
    writer_lease(db)
    events = db.scalars(select(Audit).where(Audit.tenant_id == tenant,
        Audit.action.in_(('catalog.updated', 'catalog.code_released'))).order_by(Audit.created_at.desc(), Audit.id.desc()))
    latest = {}
    for event in events:
        detail = event.detail
        change = (detail.get('changes') or {}).get('code')
        if event.action == 'catalog.updated' and not isinstance(change, dict):
            continue
        before = change.get('before') if change else detail.get('code')
        try:
            code = canonical_code(before)
        except HTTPException:
            continue
        latest.setdefault(code, event)
    # Hold all locks that we will use through commit, in deterministic order.
    keys = sorted(latest)
    for offset in range(0, len(keys), 500):
        lock_codes(db, tenant, keys[offset:offset + 500])
    current, previous = resolver(db, tenant)
    ids = {sku.id for sku in current.values()}
    added = []
    for code, event in latest.items():
        detail = event.detail
        identity = detail.get('id') or detail.get('sku_id')
        if (event.action == 'catalog.code_released' or detail.get('previous_code_transferred') or
                code in current or code in previous or identity not in ids):
            continue
        db.add(SKUCodeAlias(tenant_id=tenant, sku_id=identity, code=code,
                            replaced_at=event.created_at, replaced_by=event.actor, source='audit_backfill'))
        added.append(code)
    return added


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Код, штрихкод или связь уже заняты. Обновите данные') from None
