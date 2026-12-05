"""Bounded internal supply-delay previews and immutable evidence."""
from datetime import date
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only
from ..models import SKU
from ..workspace_models import PurchaseOrder, Receipt, Supplier
from ..supply_risk_models import SupplyRiskEvidence
from ..security import db_session, require
from ..services import supply_risk_runtime as service
from ..services.search import contains_text
from .paged_lists import page, clean_search

router = APIRouter(prefix='/supply-risk', tags=['supply-risk'])
Identity = Annotated[str, Path(min_length=1, max_length=100)]


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: StrictInt = Field(ge=1, le=2147483647)
    expected_on: date
    horizon_days: StrictInt = Field(default=84, ge=1, le=84)


class RecordInput(PreviewInput):
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    business_date: date


def order_risk_reason(order, remaining, day, evidence):
    if not remaining:
        return 'Товар по заказу уже принят.'
    if order.status == 'draft':
        return 'Заказ на согласовании. Поставка ещё не подтверждена.'
    if order.expected_on < day:
        return 'Дата поставки прошла, товар ещё не полностью принят. Уточните срок у поставщика.'
    if evidence:
        shortage = (evidence.get('baseline') or {}).get('first_shortage_on')
        if shortage and shortage < order.expected_on.isoformat():
            return f'По последней оценке запас закончится {date.fromisoformat(shortage):%d.%m.%Y}, до ожидаемой поставки.'
    return None


@router.get('/orders')
def orders(response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
           q: str | None = Query(None, max_length=120), user=Depends(require('procurement.read')), db=Depends(db_session)):
    q = clean_search(q)
    query = select(PurchaseOrder).options(load_only(PurchaseOrder.id, PurchaseOrder.tenant_id, PurchaseOrder.supplier_id, PurchaseOrder.sku_id, PurchaseOrder.version, PurchaseOrder.expected_on, PurchaseOrder.status, PurchaseOrder.quantity, PurchaseOrder.created_at, raiseload=True)).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.status.in_(['draft', 'approved', 'in_transit']),
        PurchaseOrder.sku_id.in_(select(SKU.id).where(SKU.tenant_id == user['tenant_id'])),
        PurchaseOrder.supplier_id.in_(select(Supplier.id).where(Supplier.tenant_id == user['tenant_id'])))
    if q:
        matches = select(SKU.id).where(SKU.tenant_id == user['tenant_id'], contains_text(db, (SKU.code, SKU.name), q))
        query = query.where(contains_text(db, (PurchaseOrder.id,), q) | PurchaseOrder.sku_id.in_(matches))
    def serialize(rows):
        sku_ids, supplier_ids, order_ids = {r.sku_id for r in rows}, {r.supplier_id for r in rows}, [r.id for r in rows]
        skus = {r.id: r for r in db.execute(select(SKU.id, SKU.code, SKU.name).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(sku_ids)))}
        suppliers = {r.id: r.name for r in db.execute(select(Supplier.id, Supplier.name).where(Supplier.tenant_id == user['tenant_id'], Supplier.id.in_(supplier_ids)))}
        accepted = dict(db.execute(select(Receipt.order_id, func.sum(Receipt.received)).where(Receipt.tenant_id == user['tenant_id'], Receipt.order_id.in_(order_ids)).group_by(Receipt.order_id)).all())
        day = date.fromisoformat(service.calendar(db, user['tenant_id'])['business_date'])
        latest = (select(SupplyRiskEvidence.result)
                  .where(SupplyRiskEvidence.tenant_id == PurchaseOrder.tenant_id,
                         SupplyRiskEvidence.order_id == PurchaseOrder.id,
                         SupplyRiskEvidence.order_version == PurchaseOrder.version,
                         SupplyRiskEvidence.business_date == day)
                  .order_by(SupplyRiskEvidence.created_at.desc(), SupplyRiskEvidence.id.desc())
                  .limit(1).scalar_subquery())
        evidence = dict(db.execute(select(PurchaseOrder.id, latest).where(
            PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.id.in_(order_ids))).all())
        remaining = {r.id: max(0, r.quantity - accepted.get(r.id, 0)) for r in rows}
        return [{'id': r.id, 'version': r.version, 'sku_id': r.sku_id, 'sku_code': skus[r.sku_id].code if r.sku_id in skus else None,
            'sku_name': skus[r.sku_id].name if r.sku_id in skus else None, 'supplier_name': suppliers.get(r.supplier_id),
            'expected_on': r.expected_on, 'status': r.status, 'remaining_units': remaining[r.id],
            'risk_reason': order_risk_reason(r, remaining[r.id], day, evidence.get(r.id))} for r in rows]
    return page(db, user, 'supply-risk-orders', query, PurchaseOrder, {'q': q}, limit, cursor, serialize, response)


@router.post('/{order_id}/preview')
def preview(order_id: Identity, body: PreviewInput, response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.calculate(db, user, order_id, body.expected_on, body.horizon_days, body.version)


@router.post('/{order_id}/record', status_code=201)
def record(order_id: Identity, body: RecordInput, response: Response, user=Depends(require('procurement.write')), db=Depends(db_session)):
    row, unchanged = service.record(db, user, order_id, body)
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Свидетельство уже сохранено; обновите историю') from None
    response.headers['Cache-Control'] = 'no-store'
    return {**service.present(db, user, row), 'unchanged': unchanged}


@router.get('/{order_id}/history')
def history(order_id: Identity, response: Response, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
            user=Depends(require('procurement.read')), db=Depends(db_session)):
    if not db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.id == order_id)):
        raise HTTPException(404, 'Заказ не найден')
    query = select(SupplyRiskEvidence).where(SupplyRiskEvidence.tenant_id == user['tenant_id'], SupplyRiskEvidence.order_id == order_id)
    return page(db, user, 'supply-risk-history', query, SupplyRiskEvidence, {'order_id': order_id}, limit, cursor,
        lambda rows: [{key: getattr(row, key) for key in ('id', 'business_date', 'created_at', 'state', 'order_version', 'previous_on', 'expected_on', 'horizon_days', 'origin')} for row in rows], response)


@router.get('/evidence/{identity}')
def detail(identity: Identity, response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    row = db.scalar(select(SupplyRiskEvidence).where(SupplyRiskEvidence.tenant_id == user['tenant_id'], SupplyRiskEvidence.id == identity))
    if row is None: raise HTTPException(404, 'Свидетельство не найдено')
    response.headers['Cache-Control'] = 'no-store'
    return service.present(db, user, row)
