"""Read-only sales screen API. No operation invokes marketplace clients."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import actor, db_session, require
from ...services import platform_sales_ui as service, platform_core as core
from ...services import attention_rules, calc_settings
from ...services.platform_snapshots import PREPARING_RESPONSE
from ...services.explain import secondary_sales
from . import core_schemas as s, sales_schemas as ui

router = APIRouter(prefix='/sales', tags=['platform-sales'])


def options(period: str = Query('30d', max_length=32), provider: s.Provider = 'all', user=Depends(actor), db=Depends(db_session)):
    return {'window': core.period(period, db, user), 'provider': provider}


def sales_user(user=Depends(require('sales.read'))):
    core.authorize(user, 'sales.read')
    return user


from . import insights_schemas as analyses_schemas


@router.get('/elasticity', response_model=analyses_schemas.Elasticity)
def elasticity(opts=Depends(options), user=Depends(require('finance.read')), sales=Depends(sales_user), db=Depends(db_session)):
    return secondary_sales.elasticity(db, user, **opts, settings=attention_rules.read(db, user))


@router.get('/seasonality', response_model=analyses_schemas.Seasonality)
def seasonality(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    from ...services import insight_analyses
    return insight_analyses.seasonality(db, user, **opts)


@router.get('/buyouts', response_model=analyses_schemas.Buyouts)
def buyouts(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    result = secondary_sales.buyouts(db, user, **opts, settings=attention_rules.read(db, user))
    for row in [*result['items'], *result['providers']]:
        for key in ('orders', 'sales', 'units', 'returns'):
            row.pop(key, None)
    return result


@router.get('/overview', response_model=ui.Overview)
def overview(compare: Literal['previous_period', 'previous_year', 'none'] = 'previous_period',
             opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    return attention_rules.annotate_sales(db, user, service.overview(db, user, **opts, compare=None if compare == 'none' else compare), opts['provider'])


@router.get('/abc', response_model=ui.ABC)
def abc(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    return secondary_sales.abc(db, user, **opts, settings=attention_rules.read(db, user))


@router.get('/trends', response_model=ui.Trends)
def trends(compare: Literal['previous_period', 'previous_year', 'none'] = 'previous_period',
           period: str | None = Query(None, max_length=32), provider: s.Provider = 'all',
           user=Depends(sales_user), db=Depends(db_session)):
    if period is None:
        days = calc_settings.get(db, user['tenant_id'], 'trends.analytics_days', provider)
        period = f'{days}d'
    result = service.trends(db, user, core.period(period, db, user), provider, compare=None if compare == 'none' else compare)
    settings = attention_rules.read(db, user)
    for key in ('weekly', 'monthly', 'categories'):
        for row in result[key]:
            attention_rules.annotate_cells(settings, row['metrics'], None if row['provisional'] else row.get('previous_metrics'))
    return result


@router.get('/geo', response_model=ui.Geo)
def geo(period: str = Query('30d', max_length=32), provider: s.Provider = 'all',
        days: int | None = Query(None, ge=7, le=365), sku: str | None = Query(None, max_length=100),
        user=Depends(sales_user), db=Depends(db_session)):
    return service.geo(db, user, core.period(str(days)+'d' if days else period, db, user), provider, sku)


@router.get('/funnel', response_model=ui.Funnel)
def funnel(provider: Literal['wb', 'ozon', 'ym'] = 'wb', period: str | None = Query(None, max_length=32),
           compare: Literal['previous_period', 'previous_year', 'none'] = 'previous_period',
           aggregation: Literal['week', 'day'] = 'week',
           user=Depends(sales_user), db=Depends(db_session)):
    if provider == 'wb' and aggregation == 'day':
        from ...services import wb_funnel_days
        return wb_funnel_days.report(db, user['tenant_id'], core.period(period, db, user) if period else None)
    return service.funnel(db, user, core.period(period, db, user) if period else None, provider, None if compare == 'none' else compare)


@router.get('/prices', response_model=ui.Prices, responses=PREPARING_RESPONSE)
def prices(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    from ...services import platform_snapshots
    params = dict(since=str(opts['window'].since), until=str(opts['window'].until), provider=opts['provider'])
    result = platform_snapshots.read(db, user, 'sales_prices', params, lambda: service.prices(db, user, **opts))
    return {**secondary_sales.price_effects(attention_rules.annotate_prices(db, user, result), attention_rules.read(db, user)), 'period': opts['window']}


@router.get('/ads', response_model=s.Ads)
def ads(compare: Literal['previous_period', 'previous_year', 'none'] = 'none',
        opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    from ...services.explain.marketing import annotate_ads
    from ...services.reports_v3 import previous_period
    result = annotate_ads(db, user, service.ads(db, user, **opts), **opts)
    if compare != 'none' and (prior := previous_period(opts['window'], compare)):
        result['previous_summary'] = service.ads(db, user, prior, opts['provider'])['summary']
    return result
