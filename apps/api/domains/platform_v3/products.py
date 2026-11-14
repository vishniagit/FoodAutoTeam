from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import db_session, require
from ...services import platform_products as service
from . import core_schemas as s

router = APIRouter(prefix='/products', tags=['platform-products'])


@router.get('', response_model=s.ProductPage)
def listing(q: str = Query('', max_length=120), status: Literal['active', 'draft', 'archived', ''] = 'active',
            provider: s.Provider = 'all', no_sales: bool | None = None, has_cost: bool | None = None,
            abc: Literal['', 'A', 'B', 'C'] = '', sort: Literal['name', 'revenue', 'stock', 'price'] = 'name',
            cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=200),
            user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.listing(db, user, q=q, status=status, provider=provider, no_sales=no_sales, has_cost=has_cost,
                           abc=abc, sort=sort, cursor=cursor, limit=limit)


@router.get('/{sku}/timeline', response_model=s.Timeline)
def timeline(sku: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.timeline(db, user, sku)


@router.get('/{sku}', response_model=s.ProductDetail)
def detail(sku: str, user=Depends(require('catalog.read')), db=Depends(db_session)):
    return service.detail(db, user, sku)
