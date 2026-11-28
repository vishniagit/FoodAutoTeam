from ...services.platform_read_session import read_session
from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import db_session, require
from ...services import platform_products as service
from ...services.customization import parse_value_filters
from . import core_schemas as s
from . import product_schemas as p
from . import card_audit_schemas as a
from .ops_common import private_response

router = APIRouter(prefix='/products', tags=['platform-products'])


@router.get('', response_model=p.ProductPage)
def listing(q: str = Query('', max_length=120), status: Literal['active', 'draft', 'paused', 'archived', 'off', 'component', ''] = 'active',
            period: str | None = Query(None, max_length=32), provider: s.Provider = 'all', no_sales: bool | None = None, has_cost: bool | None = None,
            abc: Literal['', 'A', 'B', 'C'] = '', sort: Literal['name', 'revenue', 'stock', 'price', 'lost_revenue'] = 'name',
            lost_filter: Literal['all', 'positive', 'missing', 'attention'] = 'all',
            category: str = Query('', max_length=100), tag: str = Query('', max_length=160), stock_level: Literal['all', 'none', 'low', 'available'] = 'all',
            attention_reason: str = Query('', max_length=64),
            attention: bool = False, only_attention: bool = False, direction: Literal['asc', 'desc'] | None = None,
            custom_filters: str = Query('[]', max_length=20000),
            cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=200),
            user=Depends(require('catalog.read')), db=Depends(read_session)):
    return service.listing(db, user, q=q, status=status, provider=provider, no_sales=no_sales, has_cost=has_cost,
                           abc=abc, sort=sort, cursor=cursor, limit=limit, category=category, tag=tag,
                           stock_level=stock_level, attention=attention, attention_reason=attention_reason, direction=direction,
                           period=period, only_attention=only_attention, lost_filter=lost_filter,
                           custom_filters=parse_value_filters(custom_filters))


@router.get('/matching', response_model=p.Matching)
def matching(user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.platform_product_sections import matching
    return matching(db, user)


@router.get('/audit', response_model=a.AuditRegistry, dependencies=[Depends(private_response)])
def audit_registry(provider: s.Provider = 'all', category: str = Query('', max_length=256),
                   group: a.AuditGroup | None = None, errors_only: bool = False,
                   sort: Literal['impact', 'score'] = 'impact', direction: Literal['asc', 'desc'] | None = None,
                   offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                   days: int | None = Query(None, ge=1, le=90),
                   user=Depends(require('catalog.read')), db=Depends(read_session)):
    from ...services.card_audit import audit_registry as build
    filters = dict(provider=provider, category=category, group=group, errors_only=errors_only,
                   sort=sort, offset=offset, limit=limit, days=days)
    if direction is not None:
        filters['direction'] = direction
    return build(db, user, filters)


@router.get('/{sku}/audit', response_model=a.CardAudit, dependencies=[Depends(private_response)])
def audit_sku(sku: str, days: int | None = Query(None, ge=1, le=90),
              user=Depends(require('catalog.read')), db=Depends(read_session)):
    from ...services.card_audit import audit_sku as build, period_for
    return build(db, user, sku, period_for(db, user, days))


@router.post('/{sku}/audit/tasks', response_model=a.AuditTaskResult, dependencies=[Depends(private_response)])
def audit_task(sku: str, body: a.AuditTaskInput, user=Depends(require('tasks.write')),
               catalog_user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.card_audit import create_task
    task = create_task(db, user, sku, body.provider, body.code, body.days)
    db.commit()
    return task


@router.post('/export', response_model=p.Export)
def export(body: p.Selection, user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.platform_product_sections import export
    return export(db, user, body.ids)


@router.get('/{sku}/timeline', response_model=s.Timeline)
def timeline(sku: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.timeline(db, user, sku)


@router.get('/{sku}/pulse', response_model=p.ProductPulse)
def pulse(sku: str, days: int = Query(28, ge=14, le=90), user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.product_pulse import pulse as build
    validate_pulse_days(days)
    return build(db, user, sku, days)


@router.post('/{sku}/pulse/export', response_model=p.Export)
def export_pulse(sku: str, days: int = Query(28, ge=14, le=90),
                 user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.product_pulse import export
    validate_pulse_days(days)
    return export(db, user, sku, days).json()


def validate_pulse_days(days):
    if days not in (14, 28, 90):
        from fastapi import HTTPException
        raise HTTPException(422, 'Выберите 14, 28 или 90 дней')


@router.get('/{sku}', response_model=p.ProductDetail)
def detail(sku: str, period: str | None = Query(None, max_length=32), provider: s.Provider = 'all',
           user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.platform_ops_cache import cached
    return cached(db, user, 'product-detail', lambda: service.detail(db, user, sku, period=period, provider=provider),
                  sku, period or '', provider)
