from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import db_session, require
from ...services import platform_products as service
from . import core_schemas as s
from . import product_schemas as p

router = APIRouter(prefix='/products', tags=['platform-products'])


@router.get('', response_model=p.ProductPage)
def listing(q: str = Query('', max_length=120), status: Literal['active', 'draft', 'archived', 'component', ''] = 'active',
            period: str | None = Query(None, max_length=32), provider: s.Provider = 'all', no_sales: bool | None = None, has_cost: bool | None = None,
            abc: Literal['', 'A', 'B', 'C'] = '', sort: Literal['name', 'revenue', 'stock', 'price'] = 'name',
            category: str = Query('', max_length=100), stock_level: Literal['all', 'none', 'low', 'available'] = 'all',
            attention: bool = False, direction: Literal['asc', 'desc'] | None = None,
            cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=200),
            user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.listing(db, user, q=q, status=status, provider=provider, no_sales=no_sales, has_cost=has_cost,
                           abc=abc, sort=sort, cursor=cursor, limit=limit, category=category,
                           stock_level=stock_level, attention=attention, direction=direction, period=period)


@router.get('/matching', response_model=p.Matching)
def matching(user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.platform_product_sections import matching
    return matching(db, user)


@router.post('/export', response_model=p.Export)
def export(body: p.Selection, user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.platform_product_sections import export
    return export(db, user, body.ids)


@router.get('/{sku}/timeline', response_model=s.Timeline)
def timeline(sku: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.timeline(db, user, sku)


@router.get('/{sku}', response_model=p.ProductDetail)
<<<<<<< HEAD
def detail(sku: str, period: str | None = Query(None, max_length=32), provider: s.Provider = 'all',
           user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.detail(db, user, sku, period=period, provider=provider)
||||||| 241cff4
def detail(sku: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.detail(db, user, sku)
=======
def detail(sku: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services.platform_ops_cache import cached
    return cached(db, user, 'product-detail', lambda: service.detail(db, user, sku), sku)
>>>>>>> platform/F4
