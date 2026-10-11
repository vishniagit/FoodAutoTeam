"""Additive read endpoints; existing CRM writes and full-array compatibility stay unchanged."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import and_, case, func, or_, select
from ..models import now
from ..workspace_models import Customer, Deal, CRMActivity
from ..security import db_session, permissions, require
from ..services.operations import money
from ..services.pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from ..services.search import contains_text
from ..services.crm_reads import STAGES, customers_query, deals_query, present_deals, activities_query, present_activity, money_sum

router = APIRouter(prefix='/crm', tags=['crm-bounded-reads'])
Stage = Literal['new', 'qualified', 'proposal', 'negotiation', 'won', 'lost']
OwnerRole = Literal['product_manager', 'marketplace_manager']
Active = Literal['all', 'true', 'false']


def clean(value):
    if value is not None:
        value = value.strip()
        if not value: raise HTTPException(422, 'Введите непустой запрос')
    return value


def context(user, endpoint, filters, cursor, response):
    digest = fingerprint(endpoint, user['tenant_id'], user['id'], user['roles'], sorted(permissions(user)), filters)
    try: bookmark = decode(cursor, digest) if cursor is not None else None
    except CursorError as error: raise HTTPException(422, str(error)) from None
    response.headers['Cache-Control'] = 'no-store'
    return digest, bookmark, bookmark.as_of if bookmark else utc(now())


def window(query, model, bookmark, at):
    query = query.where(model.created_at <= at)
    if bookmark:
        query = query.where(or_(model.created_at < bookmark.created_at,
            and_(model.created_at == bookmark.created_at, model.id < bookmark.identity)))
    return query.order_by(model.created_at.desc(), model.id.desc())


def page(rows, limit, at, digest, present):
    more = len(rows) > limit
    rows = rows[:limit]
    token = None
    if more:
        try: token = encode(Cursor(utc(rows[-1]['created_at']), rows[-1]['id'], at, digest))
        except CursorError: raise HTTPException(422, 'Не удалось сформировать страницу CRM') from None
    return {'items': present(rows), 'limit': limit, 'has_more': more, 'next_cursor': token, 'as_of': at.isoformat(),
        'cursor_signed': False, 'consistency': 'created_at_upper_bound_current_rows_not_snapshot'}


def require_deal(db, tenant, identity):
    if db.scalar(select(Deal.id).where(Deal.tenant_id == tenant, Deal.id == identity).limit(1)) is None:
        raise HTTPException(404, 'Сделка не найдена')


def customer_page(db, user, response, q, active, limit, cursor, selector=False):
    q = clean(q)
    digest, bookmark, at = context(user, 'crm-customer-options' if selector else 'crm-customers-page', {'q':q, 'active':active}, cursor, response)
    query = customers_query(user['tenant_id'])
    if selector: query = query.with_only_columns(Customer.id, Customer.name, Customer.company, Customer.active, Customer.version, Customer.created_at)
    if q is not None: query = query.where(contains_text(db, (Customer.name, Customer.company), q))
    if active != 'all': query = query.where(Customer.active.is_(active == 'true'))
    rows = db.execute(window(query, Customer, bookmark, at).limit(limit + 1)).mappings().all()
    return page(rows, limit, at, digest, lambda rows: [dict(row) for row in rows])


@router.get('/customers-page')
def customers(response:Response, q:str|None=Query(None, min_length=1, max_length=120), active:Active='all',
              limit:int=Query(25, ge=1, le=100), cursor:str|None=Query(None, max_length=2048),
              user=Depends(require('crm.read')), db=Depends(db_session)):
    return customer_page(db, user, response, q, active, limit, cursor)


@router.get('/customer-options')
def customer_options(response:Response, q:str|None=Query(None, min_length=1, max_length=120), active:Active='true',
                     limit:int=Query(25, ge=1, le=100), cursor:str|None=Query(None, max_length=2048),
                     user=Depends(require('crm.read')), db=Depends(db_session)):
    return customer_page(db, user, response, q, active, limit, cursor, True)


@router.get('/customer-options/{identity}')
def exact_option(response:Response, identity:str=Path(min_length=1, max_length=100),
                 user=Depends(require('crm.read')), db=Depends(db_session)):
    row = db.execute(select(Customer.id, Customer.name, Customer.company, Customer.active, Customer.version).where(
        Customer.tenant_id == user['tenant_id'], Customer.id == identity)).mappings().first()
    if row is None: raise HTTPException(404, 'Клиент не найден')
    response.headers['Cache-Control'] = 'no-store'
    return {**row, 'selectable': bool(row['active'])}


@router.get('/customers/{identity}')
def exact_customer(response:Response, identity:str=Path(min_length=1, max_length=100),
                   user=Depends(require('crm.read')), db=Depends(db_session)):
    row = db.execute(customers_query(user['tenant_id'], True).where(Customer.id == identity)).mappings().first()
    if row is None: raise HTTPException(404, 'Клиент не найден')
    response.headers['Cache-Control'] = 'no-store'
    return dict(row)


@router.get('/deals-page')
def deals(response:Response, q:str|None=Query(None, min_length=1, max_length=120), stage:Stage|None=None,
          owner_role:OwnerRole|None=None, customer_id:str|None=Query(None, min_length=1, max_length=100),
          limit:int=Query(25, ge=1, le=100), cursor:str|None=Query(None, max_length=2048),
          user=Depends(require('crm.read')), db=Depends(db_session)):
    q = clean(q)
    digest, bookmark, at = context(user, 'crm-deals-page', {'q':q, 'stage':stage, 'owner_role':owner_role, 'customer_id':customer_id}, cursor, response)
    query = deals_query(user['tenant_id'])
    if q is not None: query = query.where(contains_text(db, (Deal.title, Customer.name, Customer.company), q))
    if stage is not None: query = query.where(Deal.stage == stage)
    if owner_role is not None: query = query.where(Deal.owner_role == owner_role)
    if customer_id is not None: query = query.where(Deal.customer_id == customer_id)
    rows = db.execute(window(query, Deal, bookmark, at).limit(limit + 1)).mappings().all()
    return page(rows, limit, at, digest, lambda rows: present_deals(db, user, rows))


@router.get('/deals-report')
def report(response:Response, user=Depends(require('crm.read')), db=Depends(db_session)):
    columns = [func.count(Deal.id).label('total'), money_sum(db, case((Deal.stage.not_in(('won', 'lost')), Deal.amount), else_=0)).label('open_amount'),
        money_sum(db, case((Deal.stage == 'won', Deal.amount), else_=0)).label('won_amount'),
        func.coalesce(func.sum(case((Deal.stage.not_in(STAGES), 1), else_=0)), 0).label('unknown_stage_count')]
    columns.extend(func.coalesce(func.sum(case((Deal.stage == stage, 1), else_=0)), 0).label(stage) for stage in STAGES)
    row = db.execute(select(*columns).where(Deal.tenant_id == user['tenant_id'])).mappings().one()
    response.headers['Cache-Control'] = 'no-store'
    return {'total': row['total'], 'stages': [{'stage':stage, 'count':int(row[stage])} for stage in STAGES],
        'unknown_stage_count':int(row['unknown_stage_count']), 'open_amount':str(money(row['open_amount'])), 'won_amount':str(money(row['won_amount'])),
        'currency':'RUB', 'scope':'tenant_all_deals', 'filters_applied':False, 'as_of':utc(now()).isoformat(),
        'source_basis':'current_manual_crm_deals', 'consistency':'current_sql_aggregate_not_repeatable_read_snapshot'}


@router.get('/deals/{identity}')
def exact_deal(response:Response, identity:str=Path(min_length=1, max_length=100),
               user=Depends(require('crm.read')), db=Depends(db_session)):
    row = db.execute(deals_query(user['tenant_id'], True).where(Deal.id == identity)).mappings().first()
    if row is None: raise HTTPException(404, 'Сделка не найдена')
    response.headers['Cache-Control'] = 'no-store'
    return present_deals(db, user, [row])[0]


@router.get('/deals/{identity}/activities-page')
def activities(response:Response, identity:str=Path(min_length=1, max_length=100), kind:Literal['note', 'call', 'meeting']|None=None,
               limit:int=Query(25, ge=1, le=100), cursor:str|None=Query(None, max_length=2048),
               user=Depends(require('crm.read')), db=Depends(db_session)):
    require_deal(db, user['tenant_id'], identity)
    digest, bookmark, at = context(user, 'crm-activities-page', {'deal_id':identity, 'kind':kind}, cursor, response)
    query = activities_query(user, identity)
    if kind is not None: query = query.where(CRMActivity.kind == kind)
    rows = db.execute(window(query, CRMActivity, bookmark, at).limit(limit + 1)).mappings().all()
    return page(rows, limit, at, digest, lambda rows: [present_activity(row) for row in rows])


@router.get('/deals/{identity}/activities/{activity_id}')
def exact_activity(response:Response, identity:str=Path(min_length=1, max_length=100), activity_id:str=Path(min_length=1, max_length=100),
                   user=Depends(require('crm.read')), db=Depends(db_session)):
    require_deal(db, user['tenant_id'], identity)
    row = db.execute(activities_query(user, identity, True).where(CRMActivity.id == activity_id)).mappings().first()
    if row is None: raise HTTPException(404, 'Событие CRM не найдено')
    response.headers['Cache-Control'] = 'no-store'
    return present_activity(row)
