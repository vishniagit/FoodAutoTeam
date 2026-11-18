"""Commercial decisions and observed results in the existing immutable registry.

Each decision and transition is a CalculationRecord with its own fingerprint.
The task tracks work; neither task completion nor a before/after comparison
constitutes an external action or evidence of a causal uplift.
"""
from ..security import effective_roles
from copy import deepcopy
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from ..calculation_models import CalculationRecord as Record
from ..calculation_schemas import ExactInput
from ..marketplace_work_models import MarketplaceOffer as Offer
from ..models import Task
from ..security import permissions
from . import sales_decision_metrics as metrics
from .audit import log
from .catalog_code_reservation import writer_lease
from .replenishment import digest
from .task_access import can_work
from .task_transitions import record_created, change_status

ROOT, EVENT = 'sales_action', 'sales_action_event'


class CreateInput(ExactInput):
    request_key: UUID
    offer_id: str = Field(min_length=1, max_length=100)
    kind: Literal['price','ads','supply']
    since: date
    until: date
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    note: str = Field(min_length=3, max_length=2000)
    due_on: date
    expected_profit_delta: Decimal | None = Field(None, ge=-1000000000, le=1000000000, max_digits=18, decimal_places=2)

    @model_validator(mode='after')
    def dates(self):
        metrics.window(self.since, self.until)
        if not metrics.today() <= self.due_on <= metrics.today()+timedelta(days=365):
            raise ValueError('Срок решения: сегодня или в течение года')
        return self


class EventInput(ExactInput):
    request_key: UUID
    revision: int = Field(ge=1, le=10, strict=True)
    action: Literal['implemented','evaluate','cancel']
    note: str = Field(min_length=3, max_length=2000)
    source_ref: str = Field(min_length=3, max_length=1000)
    implemented_on: date | None = None
    preview_hash: str | None = Field(None, pattern=r'^[a-f0-9]{64}$')


def permitted(user, write=False):
    if ('sales.write' if write else 'sales.read') not in permissions(user):
        raise HTTPException(403, 'Нет права на решения по продажам')


def fingerprint_request(user, body, identity=None):
    return digest({'author': user['id'], 'identity':identity, 'inputs':body.model_dump(mode='json')})


def check(row):
    if digest(row.snapshot) != row.fingerprint:
        raise HTTPException(409, 'Целостность истории решения нарушена')


def replay(db, user, body, identity=None):
    row = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.request_key == str(body.request_key)))
    if row:
        if row.kind not in {ROOT, EVENT} or row.request_hash != fingerprint_request(user, body, identity):
            raise HTTPException(409, 'Ключ операции уже использован с другим содержимым')
        check(row)
    return row


def root(db, user, identity, lock=False):
    query = select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == ROOT, Record.id == identity)
    row = db.scalar(query.with_for_update() if lock else query)
    if not row:
        raise HTTPException(404, 'Решение не найдено')
    check(row)
    return row


def versions(db, user, first):
    events = list(db.scalars(select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == EVENT,
        Record.snapshot['action_id'].as_string() == first.id).order_by(Record.snapshot['revision'].as_integer()).limit(11)))
    if len(events) > 3:
        raise HTTPException(409, 'Некорректная история решения')
    previous = first
    for row in events:
        check(row)
        if row.snapshot['revision'] != previous.snapshot['revision']+1 or row.snapshot['previous_hash'] != previous.fingerprint:
            raise HTTPException(409, 'Нарушена последовательность решения')
        previous = row
    return [first, *events]


def redact(value, user):
    result = deepcopy(value)
    if 'finance.read' not in permissions(user):
        result.pop('financial', None)
        for key in ('baseline','after','delta'):
            if isinstance(result.get(key), dict):
                result[key].pop('financial', None)
    return result


def editable(db, user, first):
    task = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.id == first.snapshot['task_id']))
    return bool('sales.write' in permissions(user) and task and (first.created_by == user['id'] or can_work(db, task, user)))


def observation_snapshot(item):
    result = {'offer_id':item['offer_id'], 'sku_id':item['sku_id'], 'factor':item['factor'],
        'observation':item['observation'], 'source_hash':item['source_hash'], 'sources':item['sources'], 'price':item['price']}
    if 'financial' in item:
        result['financial'] = item['financial']
    return result


def assessment(db, user, first, latest):
    if latest['status'] != 'implemented':
        return None
    start = date.fromisoformat(latest['implemented_on'])+timedelta(days=1)
    days = (date.fromisoformat(first.snapshot['until'])-date.fromisoformat(first.snapshot['since'])).days+1
    end = start+timedelta(days=days-1)
    base = {'since':str(start), 'until':str(end), 'ready':False, 'reason':None}
    if end >= metrics.today():
        return {**base, 'reason':'Дождитесь завершения периода наблюдения'}
    item = metrics.observations(db, user, start, end, offer_id=first.snapshot['offer_id'])['items']
    if not item:
        return {**base, 'reason':'Предложение больше не относится к действующему товару'}
    item = item[0]
    before = first.snapshot['baseline']
    if item['sku_id'] != before['sku_id'] or item['factor'] != before['factor']:
        return {**base, 'reason':'Изменилось соответствие товара или единица предложения; периоды несопоставимы'}
    if not item['observation']['sales_complete'] or first.snapshot['kind'] == 'ads' and not item['observation']['ads_complete']:
        return {**base, 'reason':'Загрузите полные продажи и статистику рекламы периода'}
    after = observation_snapshot(item)
    delta = {}
    for key in ('net_revenue','net_units','units','returns','returns_amount','ad_spend','ad_orders'):
        if key.startswith('ad_') and (not before['observation']['ads_complete'] or not after['observation']['ads_complete']):
            delta[key] = None
        else:
            value = Decimal(str(after['observation'][key]))-Decimal(str(before['observation'][key]))
            delta[key] = int(value) if key in {'net_units','units','returns','ad_orders'} else metrics.decimal_money(value)
    prior_finance, later_finance = before.get('financial'), after.get('financial')
    if 'finance.read' in permissions(user) and prior_finance and later_finance:
        delta['financial'] = {'profit': metrics.decimal_money(Decimal(later_finance['profit'])-Decimal(prior_finance['profit']))
            if prior_finance['complete'] and later_finance['complete'] else None}
        expected = first.snapshot['expected_profit_delta']
        delta['financial']['against_plan'] = metrics.decimal_money(Decimal(delta['financial']['profit'])-Decimal(expected)) if delta['financial']['profit'] is not None and expected is not None else None
    result = {**base, 'ready':True, 'before':before['observation'], 'after':after, 'delta':delta,
        'comparison_basis':'observed_equal_length_periods_not_causal', 'expected_profit_delta':first.snapshot['expected_profit_delta']}
    # The same operational preview works for both sales and finance roles.
    result['preview_hash'] = digest({'action_id':first.id, 'revision':latest['revision'], 'since':str(start), 'until':str(end),
        'after':item['source_hash'], 'before':before['source_hash']})
    return result


def present(db, user, first, *, with_assessment=False):
    chain = versions(db, user, first)
    latest = chain[-1].snapshot
    result = {**{k:v for k,v in first.snapshot.items() if k not in {'baseline','status','revision'}},
        'id':first.id, 'status':latest['status'], 'revision':latest['revision'], 'baseline':redact(first.snapshot['baseline'], user),
        'created_at':first.created_at, 'can_write':editable(db, user, first),
        'implemented_on':latest.get('implemented_on'),
        'history':[{'revision':r.snapshot['revision'], 'status':r.snapshot['status'], 'note':r.snapshot['note'],
            'source_ref':r.snapshot.get('source_ref'), 'created_at':r.created_at} for r in chain],
        'result':redact(latest['result'], user) if latest.get('result') else None}
    if with_assessment:
        result['assessment'] = redact(assessment(db, user, first, latest), user) if latest['status'] == 'implemented' else None
    return result


def create(db, user, body):
    permitted(user, True)
    writer_lease(db)
    old = replay(db, user, body)
    if old:
        return {**present(db, user, root(db,user,old.snapshot['action_id'])), 'unchanged':True}
    # Serialize decisions for the same offer before checking the active task.
    offer = db.scalar(select(Offer).where(Offer.tenant_id == user['tenant_id'], Offer.id == body.offer_id).with_for_update())
    if not offer:
        raise HTTPException(404, 'Предложение недоступно')
    items = metrics.observations(db, user, body.since, body.until, offer_id=offer.id)['items']
    if not items or not items[0]['can_create']:
        raise HTTPException(422, 'Нужны действующий товар и полностью загруженные продажи')
    item = items[0]
    if item['source_hash'] != body.source_hash:
        raise HTTPException(409, 'Источники изменились; обновите показатели перед решением')
    if body.kind == 'ads' and not item['observation']['ads_complete']:
        raise HTTPException(422, 'Нужна полная статистика рекламы периода')
    event = aliased(Record)
    latest_status = select(event.snapshot['status'].as_string()).where(event.tenant_id==Record.tenant_id,
        event.kind==EVENT,event.snapshot['action_id'].as_string()==Record.id).order_by(event.snapshot['revision'].as_integer().desc()).limit(1).correlate(Record).scalar_subquery()
    active = db.scalar(select(Record).where(Record.tenant_id==user['tenant_id'],Record.kind==ROOT,
        Record.snapshot['offer_id'].as_string()==offer.id,Record.snapshot['kind'].as_string()==body.kind,
        func.coalesce(latest_status,Record.snapshot['status'].as_string()).not_in(['evaluated','cancelled'])).limit(1))
    if active:
        versions(db,user,active)
        raise HTTPException(409,'Есть незавершённое решение по этому предложению; завершите его оценку или отмените')
    ref = offer.id+':'+body.kind
    existing = db.scalar(select(Task.id).where(Task.tenant_id == user['tenant_id'], Task.source == 'sales.decision', Task.object_ref == ref, Task.status.not_in(['done','cancelled'])))
    if existing:
        raise HTTPException(409, 'По предложению уже есть такое решение; откройте очередь задач')
    identity = str(uuid5(NAMESPACE_URL, user['tenant_id']+':sales-action:'+str(body.request_key)))
    role = next((r for r in ('marketplace_manager','product_manager') if r in effective_roles(user)), 'marketplace_manager')
    task = Task(tenant_id=user['tenant_id'], title=(metrics.KINDS[body.kind]+': '+item['name']+' · '+item['account'])[:200],
        role=role, source='sales.decision', object_ref=ref,
        due_at=datetime.combine(body.due_on, time(18), ZoneInfo('Europe/Moscow')), checklist=[{'key':None,'label':body.note, 'done':False}])
    db.add(task)
    record_created(db, task, mode='manual', source_kind='sales.decision', actor=user['id'])
    snapshot = {'action_id':identity, 'revision':1, 'status':'proposed', 'kind':body.kind,
        'offer_id':offer.id, 'sku_id':item['sku_id'], 'name':item['name'], 'code':item['code'], 'account':item['account'],
        'provider':item['provider'], 'external_sku':item['external_sku'], 'since':str(body.since), 'until':str(body.until),
        'note':body.note, 'due_on':str(body.due_on), 'task_id':task.id, 'baseline':observation_snapshot(item),
        'expected_profit_delta':metrics.decimal_money(body.expected_profit_delta), 'external_writes':0}
    row = Record(id=identity, tenant_id=user['tenant_id'], sku_id=item['sku_id'], kind=ROOT, request_key=str(body.request_key),
        request_hash=fingerprint_request(user,body), fingerprint=digest(snapshot), snapshot=snapshot, created_by=user['id'])
    db.add(row);db.flush()
    log(db,user,'sales.decision_created',{'id':row.id,'task_id':task.id,'offer_id':offer.id,'kind':body.kind})
    return {**present(db,user,row), 'unchanged':False}


def transition(db, user, identity, body):
    permitted(user, True)
    writer_lease(db)
    first = root(db, user, identity, lock=True)
    old = replay(db, user, body, identity)
    if old:
        return {**present(db,user,first), 'unchanged':True}
    if not editable(db,user,first):
        raise HTTPException(403, 'Изменять решение может ответственный или руководитель')
    chain = versions(db,user,first)
    last = chain[-1]
    if last.snapshot['revision'] != body.revision:
        raise HTTPException(409, 'Решение изменилось; обновите историю')
    status = last.snapshot['status']
    if status in {'evaluated','cancelled'}:
        raise HTTPException(422, 'Решение уже завершено')
    snapshot = {'action_id':identity, 'revision':body.revision+1, 'previous_hash':last.fingerprint,
        'note':body.note, 'source_ref':body.source_ref, 'implemented_on':last.snapshot.get('implemented_on')}
    if body.action == 'implemented':
        if status != 'proposed' or body.implemented_on is None:
            raise HTTPException(422, 'Укажите дату выполнения нового решения')
        if not date.fromisoformat(first.snapshot['until']) < body.implemented_on <= metrics.today():
            raise HTTPException(422, 'Дата выполнения должна быть после исходного периода и не в будущем')
        snapshot.update(status='implemented', implemented_on=str(body.implemented_on))
    elif body.action == 'evaluate':
        result = assessment(db,user,first,last.snapshot)
        if not result or not result['ready']:
            raise HTTPException(422, result['reason'] if result else 'Сначала подтвердите выполнение решения')
        if body.preview_hash != result['preview_hash']:
            raise HTTPException(409, 'Результаты обновились; перечитайте сравнение перед сохранением')
        # Internal financial evidence is optional. Sales roles never obtain it.
        snapshot.update(status='evaluated', result=result)
    else:
        snapshot['status'] = 'cancelled'
    row = Record(id=str(uuid5(NAMESPACE_URL, user['tenant_id']+':sales-action:'+identity+':'+str(snapshot['revision']))),
        tenant_id=user['tenant_id'], sku_id=first.sku_id, kind=EVENT, request_key=str(body.request_key),
        request_hash=fingerprint_request(user,body,identity), fingerprint=digest(snapshot), snapshot=snapshot, created_by=user['id'])
    db.add(row)
    task = db.scalar(select(Task).where(Task.tenant_id == user['tenant_id'], Task.id == first.snapshot['task_id']).with_for_update())
    if task and task.status not in {'done','cancelled'}:
        target = 'done' if snapshot['status'] == 'evaluated' else 'cancelled' if snapshot['status'] == 'cancelled' else 'in_progress'
        if task.status != target:
            change_status(db,task,task.version,target,mode='manual',source_kind='sales.decision',actor=user['id'])
    db.flush()
    log(db,user,'sales.decision_'+snapshot['status'],{'id':identity,'revision':snapshot['revision'],'source_ref':body.source_ref})
    return {**present(db,user,first), 'unchanged':False}


def listing(db, user, limit=25, offset=0):
    permitted(user)
    rows = list(db.scalars(select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == ROOT)
        .order_by(Record.created_at.desc(),Record.id.desc()).offset(offset).limit(limit+1)))
    return {'items':[present(db,user,row) for row in rows[:limit]], 'has_more':len(rows)>limit, 'offset':offset}
