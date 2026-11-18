"""P27: 1C settings, receipt history and unmatched article follow-up.

    Delegates all key/freshness writes to core operations and their audit.
"""
from ...security import effective_roles
from typing import Any, Literal
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...domains import warehouse_stock as core
from ...models import Task, SKU, now
from ...security import db_session, require
from ...services import onec_attempts, onec_stock, platform_tasks
from ...services.catalog_code_reservation import writer_lease
from .core_schemas import TaskCreate, TaskDetail
from .ops_common import private_response, whole_assortment
from ...services.audit import log
from ...workspace_models import ProductLink, BundleComponent
from ...warehouse_stock_models import InventoryExpectedMovement, WarehouseStockSnapshot

router = APIRouter(tags=['platform-onec'], dependencies=[Depends(private_response)])


@router.get('/supply/warehouse/matching', response_model=dict[str, Any], dependencies=[Depends(whole_assortment)])
def matching(q: str = '', user=Depends(require('procurement.read')), db=Depends(db_session)):
    from difflib import SequenceMatcher
    from ...services.replenishment import digest
    view = onec_stock.overview(db, user['tenant_id'])
    catalog = list(db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.code)))
    components = list(db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == user['tenant_id'])))
    products = [{'id': s.id, 'code': s.code, 'name': s.name,
        'components': [{'component_id': c.component_id, 'quantity': c.quantity} for c in components if c.bundle_id == s.id]}
        for s in catalog]
    from ...services.fulfillment import decisions
    reviewed = {r.code for r in decisions(db, user['tenant_id']) if r.kind == 'article'}
    articles = [a for a in view['products'] if a['code'] not in reviewed]
    for article in articles:
        name = article['name_1c'].lower()
        ranked = sorted(products, key=lambda p: (-max(SequenceMatcher(None, name, p['name'].lower()).ratio(),
            SequenceMatcher(None, article['code'], p['code']).ratio()), p['code']))
        article['suggestions'] = ranked[:3]
    state = {'snapshot': view['snapshot']['id'] if view['snapshot'] else None,
        'links': [(p['code'], (p['sku'] or {}).get('id'), p['factor']) for p in articles]}
    return {'items': articles, 'products': [p for p in products if not q or q.lower() in (p['code']+' '+p['name']).lower()],
        'matching_hash': digest(state), 'stock_mode': 'onec_master'}


class MatchLine(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str = Field(min_length=1, max_length=64)
    sku_id: str
    factor: Decimal = Field(gt=0, le=1000000, max_digits=18, decimal_places=6)


class MatchInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    matching_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    items: list[MatchLine] = Field(min_length=1, max_length=200)


@router.put('/supply/warehouse/matching', response_model=dict[str, Any], dependencies=[Depends(whole_assortment)])
def save_matching(body: MatchInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    writer_lease(db)
    onec_stock.integration_lock(db, user['tenant_id'])
    list(db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.id).with_for_update()))
    view = matching('', user, db)
    if body.matching_hash != view['matching_hash']:
        raise HTTPException(409, 'Снимок или сопоставление изменились; обновите предложения')
    articles = {p['code'] for p in view['items']}
    if len({r.code for r in body.items}) != len(body.items):
        raise HTTPException(422, 'Повтор артикула фулфилмента')
    skus = {p['id'] for p in view['products']}
    for item in body.items:
        if item.code not in articles or item.sku_id not in skus:
            raise HTTPException(404, 'Артикул или товар отсутствует в вашей организации')
    # A separate stock account per article preserves ProductLink's existing
    # per-account SKU constraint while allowing several articles for one SKU.
    links = onec_stock.article_links(db, user['tenant_id'])
    old_skus = onec_stock.catalog(db, user['tenant_id'])
    for item in body.items:
        link = links.get(item.code)
        if link is None:
            link = ProductLink(tenant_id=user['tenant_id'], system='onec', account='stock:'+item.code,
                external_id=item.code, sku_id=item.sku_id)
            db.add(link)
        before = {'sku_id': link.sku_id, 'factor': str(link.unit_factor)}
        link.sku_id, link.unit_factor, link.status, link.confirmed_by = item.sku_id, item.factor, 'confirmed', user['id']
        log(db, user, 'warehouse.link_confirmed', {'code': item.code, 'before': before,
            'sku_id': item.sku_id, 'factor': str(item.factor)})
        from ...warehouse_stock_models import FulfillmentDecision
        from ...services.fulfillment import record_change
        decision = FulfillmentDecision(tenant_id=user['tenant_id'], kind='article', code=item.code,
            name=next(a['name_1c'] for a in view['items'] if a['code'] == item.code), confidence='low',
            status='confirmed_human', explanation='Сопоставлено человеком из новых артикулов',
            source='Ручное сопоставление фулфилмента', decided_by=user['id'],
            proposal={'sku_id': item.sku_id, 'factor': str(item.factor), 'components': []})
        db.add(decision)
        record_change(db, user, decision, None)
    db.flush()
    # Reapply the immutable raw snapshot under the new confirmed mappings.
    snapshot = onec_stock.latest(db, user['tenant_id'])
    affected = {old_skus[i.code].id for i in body.items if i.code in old_skus}
    result = onec_stock.reapply(db, user, snapshot, affected)
    db.commit()
    return result


class WarehousePolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    excluded_warehouses: list[str] = Field(max_length=200)


@router.put('/supply/warehouse/policy', response_model=dict[str, Any], dependencies=[Depends(whole_assortment)])
def policy(body: WarehousePolicy, user=Depends(require('procurement.write')), db=Depends(db_session)):
    writer_lease(db)
    row = onec_stock.monitor_settings(db, user['tenant_id'], create=True, expected_version=body.version)
    row.excluded_warehouses = sorted(set(body.excluded_warehouses))
    row.version = body.version + 1
    snapshot = onec_stock.latest(db, user['tenant_id'])
    if snapshot:
        onec_stock.reapply(db, user, snapshot)
    log(db, user, 'warehouse.policy_updated', body.model_dump())
    db.commit()
    return {'version': row.version, 'excluded_warehouses': row.excluded_warehouses}


class RollbackInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    snapshot_id: str
    reason: str = Field(min_length=3, max_length=2000)


@router.post('/supply/warehouse/rollback', response_model=dict[str, Any], dependencies=[Depends(whole_assortment)])
def rollback_snapshot(body: RollbackInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    if 'admin' not in effective_roles(user):
        raise HTTPException(403, 'Откат снимка доступен администратору')
    writer_lease(db)
    onec_stock.integration_lock(db, user['tenant_id'])
    list(db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.id).with_for_update()))
    current = onec_stock.latest(db, user['tenant_id'])
    if current is None or current.id != body.snapshot_id:
        raise HTTPException(409, 'Текущий снимок изменился')
    previous = db.scalar(select(WarehouseStockSnapshot).where(WarehouseStockSnapshot.tenant_id == user['tenant_id'],
        WarehouseStockSnapshot.id != current.id).order_by(WarehouseStockSnapshot.as_of.desc(),
            WarehouseStockSnapshot.created_at.desc(), WarehouseStockSnapshot.id.desc()).limit(1))
    # Preserve the rejected snapshot and its rows in ImportBatch/audit, then
    # remove it from the active history so a future-dated legacy load can recover.
    from ...workspace_models import ImportBatch
    from ...warehouse_stock_models import WarehouseStockRow
    items = onec_stock.snapshot_items(db, user['tenant_id'], current)
    from ...workspace_models import Receipt
    from ...services.operations import owned
    lot_changes = {}
    for change in (current.summary or {}).get('lot_reconciliation', []):
        before = lot_changes.get(change['receipt_id'], change)['before']
        lot_changes[change['receipt_id']] = {**change, 'before': before}
    for change in lot_changes.values():
        lot = owned(db, Receipt, change['receipt_id'], user['tenant_id'])
        if lot.version != change['version'] or lot.remaining != change['after']:
            raise HTTPException(409, 'После снимка партия изменена; сначала сверьте документы и партии')
        lot.remaining = change['before']
        lot.version += 1
        log(db, user, 'inventory.onec_lot_rollback', change)
    db.add(ImportBatch(tenant_id=user['tenant_id'], stream='onec:rollback', source_key=current.id,
        payload_hash=current.payload_hash, row_count=current.row_count,
        payload={'as_of': str(current.as_of), 'reason': body.reason,
            'source': current.source, 'filename': current.filename, 'author': current.author,
            'loaded_at': str(current.created_at), 'summary': current.summary, 'rows': [
            {**r, 'quantity': str(r['quantity'])} for r in items]}))
    from sqlalchemy import delete
    db.execute(delete(WarehouseStockRow).where(WarehouseStockRow.tenant_id == user['tenant_id'], WarehouseStockRow.snapshot_id == current.id))
    db.delete(current); db.flush()
    skus, _, _, _, _ = onec_stock.totals_by_sku(db, user['tenant_id'], items)
    previous_codes = {i['code'] for i in onec_stock.snapshot_items(db, user['tenant_id'], previous)} if previous else set()
    for r in items:
        if r['code'] in skus and not any(skus.get(c) == skus[r['code']] for c in previous_codes):
            skus[r['code']].stock = 0
    value = onec_stock.reapply(db, user, previous) if previous else {'snapshot_id': None}
    log(db, user, 'warehouse.snapshot_rolled_back', {'snapshot_id': body.snapshot_id, 'restored_id': previous.id if previous else None, 'reason': body.reason})
    db.commit()
    return value


@router.get('/supply/warehouse/movements', response_model=dict[str, Any], dependencies=[Depends(whole_assortment)])
def movements(user=Depends(require('procurement.read')), db=Depends(db_session)):
    from ...services.inventory import pending
    return {'items': [{k: getattr(m, k) for k in ('id', 'sku_id', 'kind', 'reference', 'quantity', 'snapshot_id', 'created_at')}
        for m in pending(db, user['tenant_id'])],
        'shipments': onec_stock.fulfillment_totals(db, user['tenant_id'], onec_stock.latest(db, user['tenant_id']))}


@router.post('/supply/warehouse/movements/{identity}/accounted', response_model=dict[str, Any], dependencies=[Depends(whole_assortment)])
def account_movement(identity: str, body: RollbackInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    onec_stock.integration_lock(db, user['tenant_id'])
    from ...services.operations import owned
    from ...services.inventory import reconcile_lots
    row = owned(db, InventoryExpectedMovement, identity, user['tenant_id'])
    if row.accounted_snapshot_id:
        if row.accounted_snapshot_id != body.snapshot_id:
            raise HTTPException(409, 'Движение уже сверено с другим снимком')
        return {'id': identity, 'accounted_snapshot_id': row.accounted_snapshot_id, 'unchanged': True}
    snapshot = onec_stock.latest(db, user['tenant_id'])
    if not snapshot or snapshot.id != body.snapshot_id or snapshot.id == row.snapshot_id:
        raise HTTPException(409, 'Выберите новый текущий снимок фулфилмента, содержащий документ')
    from ...services.queue_health import utc
    if utc(snapshot.created_at) < utc(row.created_at):
        raise HTTPException(409, 'Снимок получен до складского документа')
    row.accounted_snapshot_id, row.accounted_by = snapshot.id, user['id']
    db.flush()
    sku = owned(db, SKU, row.sku_id, user['tenant_id'])
    reconcile_lots(db, user, sku)
    log(db, user, 'inventory.onec_accounted', {'id': identity, **body.model_dump()})
    db.commit()
    return {'id': identity, 'accounted_snapshot_id': snapshot.id}


@router.get('/settings/onec-stock', response_model=dict[str, Any])
def settings(user=Depends(require('integrations.read')), db=Depends(db_session)):
    from ...services.queue_health import utc
    value = core.settings(user, db)
    warehouse = onec_stock.overview(db, user['tenant_id'])
    snapshot = onec_stock.latest(db, user['tenant_id'])
    attempts = [{'created_at': utc(row.created_at),
                 **{k: getattr(row, k) for k in ('id', 'status', 'code', 'reason', 'size_bytes', 'row_count', 'as_of', 'key_prefix')}}
                for row in onec_attempts.history(db, user['tenant_id'])]
    return {**value, 'snapshot': warehouse['snapshot'], 'history': warehouse['history'], 'attempts': attempts,
            'matched': sum(bool(row['sku']) for row in warehouse['products']) if snapshot else None,
            'unmatched': sum(not row['sku'] for row in warehouse['products']) if snapshot else None,
            'rows': snapshot.row_count if snapshot else None,
            'warehouse_freshness': onec_stock.warehouse_freshness(db, user['tenant_id'])}


@router.post('/settings/onec-stock/key', response_model=dict[str, str])
def issue(user=Depends(require('integrations.write')), db=Depends(db_session)):
    return core.issue(user, db)


@router.delete('/settings/onec-stock/key', response_model=dict[str, bool])
def revoke(user=Depends(require('integrations.write')), db=Depends(db_session)):
    return core.revoke(user, db)


class KeyCheck(BaseModel):
    ok: bool
    code: Literal['key_valid', 'invalid_key', 'revoked_key']
    detail: str


@router.post('/settings/onec-stock/check-key', response_model=KeyCheck)
def check_key(key: str = Header(default='', alias='X-Integration-Key'),
              user=Depends(require('integrations.write')), db=Depends(db_session)):
    credential = onec_attempts.find_key(db, key)
    if not credential or credential.tenant_id != user['tenant_id']:
        return KeyCheck(ok=False, code='invalid_key', detail='Неверный ключ интеграции')
    onec_stock.integration_lock(db, user['tenant_id'])
    db.refresh(credential)
    if credential.revoked_at:
        return KeyCheck(ok=False, code='revoked_key', detail='Ключ отозван')
    return KeyCheck(ok=True, code='key_valid', detail='Ключ действует. Снимок не записан')


@router.put('/settings/onec-stock/freshness', response_model=dict[str, Any])
def freshness(body: core.FreshnessInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    return core.save_freshness(body, user, db)


class MatchTask(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str = Field(min_length=1, max_length=64)


@router.post('/supply/warehouse/matching-task', response_model=TaskDetail,
             dependencies=[Depends(require('catalog.read')), Depends(whole_assortment)])
def matching_task(body: MatchTask, user=Depends(require('tasks.write')), db=Depends(db_session)):
    # P15 maps marketplace offers only. A 1C article needs catalog review.
    writer_lease(db)
    row = next((row for row in onec_stock.overview(db, user['tenant_id'])['products'] if row['code'] == body.code), None)
    if row is None:
        raise HTTPException(404, 'Артикул отсутствует в последнем снимке фулфилмента')
    if row['sku']:
        raise HTTPException(409, 'Артикул уже сопоставлен с товаром')
    ref = 'onec:' + body.code
    role = 'head' if effective_roles(user) & {'head', 'admin'} else sorted(effective_roles(user))[0]
    existing = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.object_ref == ref,
        Task.source == 'manual', Task.role == role, Task.status.not_in(['done', 'cancelled'])))
    if existing:
        return platform_tasks.detail(db, user, platform_tasks.get(db, user, existing.id))
    value = platform_tasks.create(db, user, TaskCreate(title='Сопоставить артикул фулфилмента: ' + body.code,
        role=role, due_on=now().date()+timedelta(days=1)))
    task = platform_tasks.get(db, user, value['id'])
    task.object_ref = ref
    from ...services.audit import log
    log(db, user, 'warehouse.matching_requested', {'task_id': task.id, 'code': body.code})
    db.flush()
    value = platform_tasks.detail(db, user, task)
    db.commit()
    return value
