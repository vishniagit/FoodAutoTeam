"""Readiness, policies, decisions and the stop switch for the operating autopilot."""
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from ..models import now
from ..security import require, db_session, permissions
from ..autopilot_models import AutopilotControl as Control, AutopilotPolicy as Policy, AutopilotAction as Action, AutopilotEvidence as Evidence
from ..autopilot_schemas import Kind, Provider, PolicyInput, EconomicsInput, DecisionInput, PauseInput
from ..services import autopilot as service
from ..services.audit import log

router = APIRouter(prefix='/v2/autopilot', tags=['autopilot'])
READS = {'price': 'sales.read', 'ads': 'sales.read', 'reply': 'reviews.read', 'content': 'content.read',
         'purchase': 'procurement.read', 'shipment': 'procurement.read', 'development': 'development.read', 'finance': 'finance.read'}


def visible(user):
    return {kind for kind, right in READS.items() if right in permissions(user)}


def present(row, user):
    data = service.action_data(row)
    if 'finance.read' not in permissions(user):
        data.pop('reserved_amount', None)
        data.pop('source_hash', None)
        data.pop('source_snapshot', None)
        data['payload'] = {key: value for key, value in data['payload'].items() if key not in ('unit_cost',)}
        data['result'] = {key: value for key, value in data['result'].items() if key not in ('requested_budget',)}
    return data


def owned(db, user, identity):
    row = db.scalar(select(Action).where(Action.tenant_id == user['tenant_id'], Action.id == identity))
    if row is None or row.kind not in visible(user):
        raise HTTPException(404, 'Действие не найдено')
    return row


@router.get('/status')
def status(response: Response, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    kinds = visible(user)
    control = db.scalar(select(Control).where(Control.tenant_id == user['tenant_id']))
    policies = []
    for row in db.scalars(select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.kind.in_(kinds)).order_by(Policy.kind, Policy.provider)):
        data = service.policy_data(row)
        if 'finance.read' not in permissions(user):
            data['settings'] = {key: value for key, value in row.settings.items() if key not in ('daily_budget', 'finance_map')}
        policies.append(data)
    counts = dict(db.execute(select(Action.status, func.count()).where(Action.tenant_id == user['tenant_id'],
        Action.kind.in_(kinds)).group_by(Action.status)).all())
    from ..connectors.autopilot import enabled
    capabilities = [{'kind': k, 'label': service.KINDS[k], 'provider': p,
        'can_configure': 'automation.write' in permissions(user) and service.can_operate(user, k),
        'external': k in service.EXTERNAL, 'enabled': enabled(p, k, user['tenant_id']) if k in service.EXTERNAL else True}
        for k in sorted(kinds) for p in ('wb', 'ozon')]
    return {'control': {'paused': control.paused if control else False, 'version': control.version if control else 0,
        **({'daily_budget': str(control.daily_budget) if control else '0.00'} if 'finance.read' in permissions(user) else {})},
        'policies': policies, 'counts': counts, 'capabilities': capabilities,
        'can_configure': 'automation.write' in permissions(user), 'as_of': now(), 'shadow_days': 7}


@router.get('/readiness')
def readiness(response: Response, offset: int = Query(0, ge=0, le=10000000), limit: int = Query(25, ge=1, le=100),
              provider: Provider | None = None, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    from ..services.autopilot_readiness import report
    data = report(db, user['tenant_id'], offset, limit, provider)
    if 'finance.read' not in permissions(user):
        for row in data['items']:
            row.pop('economics', None)
            row.pop('minimum_price', None)
            row.pop('source_hash', None)
    return data


@router.put('/policies/{kind}/{provider}')
def configure(kind: Kind, provider: Provider, body: PolicyInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    try:
        row = service.configure(db, user, kind, provider, body)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Настройки изменились параллельно; обновите страницу') from None
    return service.policy_data(row)


@router.put('/economics/{sku_id}/{provider}')
def economics(sku_id: str, provider: Provider, body: EconomicsInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    try:
        value = service.save_economics(db, user, sku_id, provider, body)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Экономика изменена параллельно') from None
    return value


@router.post('/pause')
def pause(body: PauseInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    if body.daily_budget is not None and 'finance.write' not in permissions(user):
        raise HTTPException(403, 'Дневной бюджет меняет сотрудник с правом записи финансов')
    service.lease(db)
    row = db.scalar(select(Control).where(Control.tenant_id == user['tenant_id']).with_for_update())
    if (row.version if row else 0) != body.version:
        raise HTTPException(409, 'Настройки остановки изменились')
    if row is None:
        row = Control(tenant_id=user['tenant_id'], paused=body.paused, daily_budget=body.daily_budget or 0)
        db.add(row)
    else:
        row.paused, row.version = body.paused, row.version + 1
        if body.daily_budget is not None:
            row.daily_budget = body.daily_budget
    log(db, user, 'autopilot.control_changed', {'paused': row.paused, 'daily_budget': str(row.daily_budget)})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Настройки изменены параллельно') from None
    return {'version': row.version, 'paused': row.paused, 'daily_budget': str(row.daily_budget)}


@router.post('/check')
def check(user=Depends(require('automation.write')), db=Depends(db_session)):
    service.lease(db)
    kinds = [kind for kind in service.KINDS if service.can_operate(user, kind)]
    rows = list(db.scalars(select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.kind.in_(kinds)).with_for_update()))
    result = []
    for row in rows:
        row.last_result = service.run(db, row)
        row.last_run_at, row.next_run_at = now(), now() + timedelta(minutes=5)
        result.append({'kind': row.kind, 'provider': row.provider, **row.last_result})
    db.commit()
    return {'results': result, 'external_writes': 0}


@router.get('/actions')
def actions(response: Response, status: str | None = Query(None, max_length=30), offset: int = Query(0, ge=0, le=10000000),
            limit: int = Query(25, ge=1, le=100), user=Depends(require('autopilot.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    query = select(Action).where(Action.tenant_id == user['tenant_id'], Action.kind.in_(visible(user)))
    if status:
        if status not in {'observed', 'blocked', 'awaiting_approval', 'queued', 'running', 'verifying', 'uncertain', 'succeeded', 'failed', 'cancelled', 'superseded'}:
            raise HTTPException(422, 'Неизвестное состояние')
        query = query.where(Action.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(Action.created_at.desc(), Action.id).offset(offset).limit(limit)))
    return {'items': [present(row, user) for row in rows],
        'pagination': {'offset': offset, 'limit': limit, 'total': total, 'has_more': offset + limit < total}}


@router.get('/actions/{identity}')
def detail(identity: str, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    row = owned(db, user, identity)
    return present(row, user)


@router.get('/actions/{identity}/evidence')
def evidence(identity: str, offset: int = Query(0, ge=0, le=10000000), limit: int = Query(25, ge=1, le=100),
             user=Depends(require('autopilot.read')), db=Depends(db_session)):
    row = owned(db, user, identity)
    records = list(db.scalars(select(Evidence).where(Evidence.tenant_id == row.tenant_id, Evidence.action_id == row.id)
        .order_by(Evidence.created_at, Evidence.id).offset(offset).limit(limit + 1)))
    return {'items': [{'event': r.event, 'created_at': r.created_at,
        'snapshot': r.snapshot if 'finance.read' in permissions(user) else {k: v for k, v in r.snapshot.items() if k in ('version', 'status', 'reason')}}
        for r in records[:limit]], 'has_more': len(records) > limit}


@router.post('/actions/{identity}/approve')
def approve(identity: str, body: DecisionInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    row = service.decide(db, user, identity, body, True)
    db.commit()
    return present(row, user)


@router.post('/actions/{identity}/cancel')
def cancel(identity: str, body: DecisionInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    row = service.decide(db, user, identity, body, False)
    db.commit()
    return present(row, user)


@router.post('/actions/{identity}/retry')
def retry(identity: str, body: DecisionInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    row = service.retry(db, user, identity, body)
    db.commit()
    return present(row, user)


@router.get('/ledger')
def ledger(since: date, until: date, user=Depends(require('finance.read')), db=Depends(db_session)):
    if since > until or (until - since).days > 365:
        raise HTTPException(422, 'Выберите период до 366 дней')
    from ..services.autopilot_finance import report
    return report(db, user['tenant_id'], since, until)


@router.get('/finance-categories')
def finance_categories(provider: Provider, user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..marketplace_work_models import MarketplaceFact as Fact, MarketplaceAccount as Account
    from ..services.autopilot_finance import components
    rows = list(db.scalars(select(Fact).join(Account,
        (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id)).where(
            Fact.tenant_id == user['tenant_id'], Account.provider == provider, Fact.kind == 'finance')
        .order_by(Fact.updated_at.desc(), Fact.id).limit(500)))
    counts = {}
    for row in rows:
        for _, _, category, _ in components(row, provider):
            counts[category] = counts.get(category, 0) + 1
    return {'items': [{'category': category, 'count': count} for category, count in sorted(counts.items())],
            'sampled_operations': len(rows), 'sample_limit': 500}
