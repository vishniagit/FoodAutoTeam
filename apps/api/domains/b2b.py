"""Evidence-backed B2B samples → terms → listing → first/repeat order.

These are internal recorded outcomes. A recorded order neither creates a PO
nor sends anything to the customer.
"""
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from ..models import SKU
from ..workspace_models import Deal, Customer
from ..discovery_models import DevelopmentDossier
from ..lifecycle_models import B2BTrack, B2BEvidence
from ..security import db_session, require, permissions
from ..services.operations import owned, claim
from ..services.discovery_contracts import Strict
from ..services.discovery import digest
from ..services.audit import log
from ..services.task_access import can_work
from ..models import Task

router = APIRouter(prefix='/v2/b2b', tags=['b2b'])
STAGES = [('sample', 'Образец'), ('terms', 'Условия'), ('listing', 'Листинг'), ('first_order', 'Первый заказ'), ('repeat', 'Повторный заказ'), ('complete', 'Повтор подтверждён')]
NEXT = dict(zip([s[0] for s in STAGES[:-1]], [s[0] for s in STAGES[1:]]))


def access(db, user, deal):
    if not can_work(db, Task(role=deal.owner_role, assignee_id=deal.assignee_id), user): raise HTTPException(403, 'Изменять этап может ведущий сделку или руководитель')


def present(db, user, row):
    def reference(model, identity):
        source = db.scalar(select(model).where(model.tenant_id == user['tenant_id'], model.id == identity))
        if not source: raise HTTPException(404, 'Связанный объект отсутствует в организации')
        return source
    deal = reference(Deal, row.deal_id); sku = reference(SKU, row.sku_id)
    customer = reference(Customer, deal.customer_id)
    return {key: getattr(row, key) for key in ('id', 'deal_id', 'sku_id', 'dossier_id', 'stage', 'due_on', 'next_step', 'version')} | {
        'deal': deal.title, 'deal_stage': deal.stage, 'product': sku.name, 'customer': customer.name,
        'can_write': 'crm.write' in permissions(user) and can_work(db, Task(role=deal.owner_role, assignee_id=deal.assignee_id), user)}


@router.get('/deal-options')
def options(q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=100000), user=Depends(require('crm.read')), db=Depends(db_session)):
    query = select(Deal).where(Deal.tenant_id == user['tenant_id'], Deal.stage != 'lost')
    if q: query = query.where(Deal.title.icontains(q, autoescape=True))
    rows = list(db.scalars(query.order_by(Deal.id).offset(offset).limit(11)))
    return {'items': [{'id': row.id, 'title': row.title} for row in rows[:10]], 'has_more': len(rows) > 10}


@router.get('')
def listing(response: Response, track: str | None = Query(None, max_length=100), sku: str | None = Query(None, max_length=100),
            offset: int = Query(0, ge=0, le=100000), user=Depends(require('crm.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    query = select(B2BTrack).where(B2BTrack.tenant_id == user['tenant_id'])
    if track: query = query.where(B2BTrack.id == track)
    if sku: query = query.where(B2BTrack.sku_id == sku)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(B2BTrack.due_on, B2BTrack.id).offset(offset).limit(25)).all()
    return {'items': [present(db, user, row) for row in rows], 'total': total, 'stages': [{'key': k, 'label': v} for k, v in STAGES], 'can_write': 'crm.write' in permissions(user)}


class Create(Strict):
    request_key: str = Field(min_length=8, max_length=100)
    deal_id: str = Field(min_length=1, max_length=100)
    sku_id: str = Field(min_length=1, max_length=100)
    dossier_id: str | None = Field(None, max_length=100)
    due_on: date
    next_step: str = Field(min_length=3, max_length=500)


def replay(db, user, body):
    row = db.scalar(select(B2BEvidence).where(B2BEvidence.tenant_id == user['tenant_id'], B2BEvidence.request_key == body.request_key))
    if row and row.request_hash != digest(body.model_dump(mode='json')): raise HTTPException(409, 'Ключ операции уже использован с другим содержимым')
    return row


def record(db, user, row, body, action, source='', note=''):
    db.add(B2BEvidence(tenant_id=user['tenant_id'], track_id=row.id, request_key=body.request_key,
        request_hash=digest(body.model_dump(mode='json')), action=action, source_ref=source, note=note, actor=user['id'],
        snapshot={key: str(getattr(row, key)) for key in ('stage', 'due_on', 'next_step', 'version')}))
    log(db, user, 'b2b.' + action, {'track_id': row.id, 'source_ref': source})


@router.post('', status_code=201)
def create(body: Create, user=Depends(require('crm.write')), db=Depends(db_session)):
    old = replay(db, user, body)
    if old: return present(db, user, owned(db, B2BTrack, old.track_id, user['tenant_id']))
    deal = owned(db, Deal, body.deal_id, user['tenant_id']); access(db, user, deal)
    if deal.stage == 'lost': raise HTTPException(422, 'Сделка закрыта как проигранная')
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    if sku.status == 'archived': raise HTTPException(422, 'Выберите действующий товар')
    if body.dossier_id:
        dossier = owned(db, DevelopmentDossier, body.dossier_id, user['tenant_id'])
        if dossier.sku_id != body.sku_id: raise HTTPException(422, 'Досье относится к другому товару')
    row = B2BTrack(tenant_id=user['tenant_id'], **body.model_dump(exclude={'request_key'})); db.add(row)
    try:
        db.flush(); record(db, user, row, body, 'created'); db.commit()
    except IntegrityError:
        db.rollback(); old = replay(db, user, body)
        if old: return present(db, user, owned(db, B2BTrack, old.track_id, user['tenant_id']))
        raise HTTPException(409, 'Товар уже связан с этой сделкой')
    return present(db, user, row)


class Decision(Strict):
    request_key: str = Field(min_length=8, max_length=100)
    version: int = Field(ge=1, strict=True)
    action: Literal['advance', 'reschedule']
    due_on: date
    next_step: str = Field(min_length=3, max_length=500)
    source_ref: str = Field(min_length=3, max_length=500)
    note: str = Field(min_length=3, max_length=2000)


@router.post('/{identity}/decisions')
def decide(identity: str, body: Decision, user=Depends(require('crm.write')), db=Depends(db_session)):
    row = owned(db, B2BTrack, identity, user['tenant_id'])
    deal = owned(db, Deal, row.deal_id, user['tenant_id']); access(db, user, deal)
    old = replay(db, user, body)
    if old:
        if old.track_id != identity: raise HTTPException(409, 'Операция относится к другой записи')
        return present(db, user, row)
    if deal.stage == 'lost': raise HTTPException(422, 'Сделка проиграна: сначала верните её в работу')
    if body.action == 'advance' and row.stage not in NEXT: raise HTTPException(422, 'Все этапы завершены')
    claim(db, row, body.version)
    if body.action == 'advance': row.stage = NEXT[row.stage]
    row.due_on = body.due_on; row.next_step = body.next_step
    record(db, user, row, body, body.action, body.source_ref, body.note)
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Решение уже записано, обновите историю')
    return present(db, user, row)


@router.get('/{identity}/evidence')
def evidence(identity: str, response: Response, offset: int = Query(0, ge=0, le=100000), user=Depends(require('crm.read')), db=Depends(db_session)):
    owned(db, B2BTrack, identity, user['tenant_id']); response.headers['Cache-Control'] = 'no-store'
    query = select(B2BEvidence).where(B2BEvidence.tenant_id == user['tenant_id'], B2BEvidence.track_id == identity)
    rows = list(db.scalars(query.order_by(B2BEvidence.created_at.desc(), B2BEvidence.id).offset(offset).limit(26)))
    return {'items': [{key: getattr(row, key) for key in ('id', 'action', 'source_ref', 'note', 'actor', 'snapshot', 'created_at')} for row in rows[:25]], 'has_more': len(rows) > 25}
