"""Read-only sales screen API. No operation invokes marketplace clients."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import actor, db_session, require
from ...services import platform_sales as service, platform_core as core
from . import core_schemas as s

router = APIRouter(prefix='/sales', tags=['platform-sales'])


def options(period: str = Query('30d', max_length=32), provider: s.Provider = 'all', user=Depends(actor), db=Depends(db_session)):
    return {'window': core.period(period, db, user), 'provider': provider}


def sales_user(user=Depends(require('sales.read'))):
    core.authorize(user, 'sales.read')
    return user


@router.get('/overview', response_model=s.SalesOverview)
def overview(compare: Literal['previous_period', 'previous_year', 'none'] = 'previous_period',
             opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    return service.overview(db, user, **opts, compare=None if compare == 'none' else compare)


@router.get('/abc', response_model=s.ABC)
def abc(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    return service.abc(db, user, **opts)


@router.get('/trends', response_model=s.Trends)
def trends(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    return service.trends(db, user, **opts)


@router.get('/geo', response_model=s.Geo)
def geo(days: int = Query(30, ge=7, le=365), sku: str | None = Query(None, max_length=100),
        user=Depends(sales_user), db=Depends(db_session)):
    return service.geo(db, user, days, sku)


@router.get('/funnel', response_model=s.Funnel)
def funnel(provider: Literal['wb', 'ozon', 'ym'] = 'wb', user=Depends(sales_user), db=Depends(db_session)):
    return service.funnel(db, user, provider)


@router.get('/prices', response_model=s.Prices)
def prices(provider: s.Provider = 'all', user=Depends(sales_user), db=Depends(db_session)):
    return service.prices(db, user, provider)


@router.get('/ads', response_model=s.Ads)
def ads(opts=Depends(options), user=Depends(sales_user), db=Depends(db_session)):
    return service.ads(db, user, **opts)
