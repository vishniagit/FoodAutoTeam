"""P12 read-only supply screens backed by existing calculations."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...security import db_session, require
from ...workspace_models import Supplier
from ...services import stock_v2, wb_stock_v2, turnover_v2, stuck_v2, onec_stock, shipments_v2, purchase_orders_v2, supplier_directory, lots_v2
from ...domains.workspace_v2 import recommendations
from ...services.platform_ops_cache import cached
from . import ops_schemas as s
from .ops_common import private_response, whole_assortment

router = APIRouter(prefix='/supply', tags=['platform-supply'], dependencies=[Depends(private_response), Depends(whole_assortment)])


def screen(data):
    populated = any(data.get(key) for key in ('items', 'products', 'snapshot'))
    return {'data': jsonable_encoder(data), 'reason': None if populated else 'Нет загруженных данных; проверьте источники'}


def horizon(days):
    if days not in (14, 28, 42):
        raise HTTPException(422, 'Запас — 14, 28 или 42 дня')
    return days


@router.get('/replenishment', response_model=s.SupplyScreen)
def replenishment(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return cached(db, user, 'replenishment', lambda: screen(recommendations(user, db)))


@router.get('/stock', response_model=s.SupplyScreen)
def stock(provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all', user=Depends(require('catalog.read')), db=Depends(db_session)):
    return cached(db, user, 'stock', lambda: screen(stock_v2.overview(db, user, provider)), provider)


@router.get('/warehouse', response_model=s.SupplyScreen)
def warehouse(user=Depends(require('catalog.read')), db=Depends(db_session)):
    return screen(onec_stock.overview(db, user['tenant_id']))


@router.get('/wb', response_model=s.SupplyScreen)
def wb(days: int = Query(28), user=Depends(require('catalog.read')), db=Depends(db_session)):
    horizon(days)
    return cached(db, user, 'wb-stock', lambda: screen(wb_stock_v2.report(db, user, days)), days)


@router.get('/stuck', response_model=s.SupplyScreen)
def stuck(user=Depends(require('catalog.read')), db=Depends(db_session)):
    return cached(db, user, 'stuck', lambda: screen(stuck_v2.report(db, user)))


@router.get('/turnover', response_model=s.SupplyScreen)
def turnover(user=Depends(require('catalog.read')), db=Depends(db_session)):
    return cached(db, user, 'turnover', lambda: screen(turnover_v2.report(db, user)))


@router.get('/ozon-regions', response_model=s.SupplyScreen)
def ozon_regions(days: int = Query(28), user=Depends(require('catalog.read')), db=Depends(db_session)):
    horizon(days)
    return cached(db, user, 'ozon-regions', lambda: screen(shipments_v2.plan(db, user, days)), days)


@router.get('/orders', response_model=s.SupplyScreen)
def orders(supplier: str | None = Query(None, max_length=128), sku: str | None = Query(None, max_length=128),
           user=Depends(require('procurement.read')), db=Depends(db_session)):
    return cached(db, user, 'orders', lambda: screen(purchase_orders_v2.listing(db, user, supplier, sku)), supplier, sku)


@router.get('/suppliers', response_model=s.Items)
def suppliers(user=Depends(require('suppliers.read')), db=Depends(db_session)):
    rows = list(db.scalars(select(Supplier).where(Supplier.tenant_id == user['tenant_id']).order_by(Supplier.name)))
    return jsonable_encoder({'items': supplier_directory.present(db, user, rows)})


@router.get('/lots', response_model=s.SupplyScreen)
def lots(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return cached(db, user, 'lots', lambda: screen(lots_v2.listing(db, user)))
