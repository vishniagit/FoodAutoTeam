"""P12 read-only supply screens backed by existing calculations."""
from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...security import db_session, require
from ...workspace_models import Supplier
from ...services import stock_v2, wb_stock_v2, turnover_v2, stuck_v2, onec_stock, shipments_v2, purchase_orders_v2, supplier_directory, lots_v2
from ...domains.workspace_v2 import recommendations
from ...services.platform_ops_cache import cached
from ...services.explain import supply as detail
from . import ops_schemas as s
from .ops_common import private_response, whole_assortment
from .core_schemas import TaskCreate, TaskDetail
from .insights_schemas import Forecast

router = APIRouter(prefix='/supply', tags=['platform-supply'], dependencies=[Depends(private_response), Depends(whole_assortment)])


@router.get('/forecast', response_model=Forecast, dependencies=[Depends(require('sales.read')), Depends(require('catalog.read'))])
def forecast(period: str = Query('30d', max_length=32), provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
             user=Depends(require('procurement.read')), db=Depends(db_session)):
    from ...services import insight_analyses, platform_core
    window = platform_core.period(period, db, user)
    stock = stock_v2.overview(db, user, provider)
    data = insight_analyses.forecast(db, user, window, provider, stock=stock)
    from ...services import attention_rules
    settings = attention_rules.read(db, user)
    warning = detail.source_warning(settings, stock)
    return {**detail.mark(data, warning), 'period': window}


def screen(data):
    populated = any(data.get(key) for key in ('items', 'products', 'snapshot'))
    return {'data': jsonable_encoder(data), 'reason': None if populated else 'Нет загруженных данных; проверьте источники'}


def horizon(days):
    if days not in (14, 28, 42):
        raise HTTPException(422, 'Запас — 14, 28 или 42 дня')
    return days


@router.get('/replenishment', response_model=s.SupplyScreen)
def replenishment(provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
                  user=Depends(require('procurement.read')), db=Depends(db_session)):
    def build():
        data = recommendations(user, db)
        stock = stock_v2.overview(db, user)
        data['sources'] = stock['sources']
        data['warehouse_freshness'] = freshness
        channels = defaultdict(list)
        for row in stock['products']:
            channels[row['id']].append({key: row[key] for key in ('provider', 'available', 'stale', 'quantity_complete')})
        for item in data['items']:
            item['channels'] = channels[item['id']]
        return screen(data)
    freshness = onec_stock.warehouse_freshness(db, user['tenant_id'])
    result = cached(db, user, 'replenishment', build, freshness['status'], 'excluded-accounts')
    detail.annotate(db, user, result['data'], 'replenishment')
    from ...services import calc_settings, lost_revenue
    window = lost_revenue.default_period(db, user, provider)
    result['data']['stockout_days'] = calc_settings.get(db, user['tenant_id'], 'supply.stockout_days', provider)
    items = result['data']['items']
    loss, total = lost_revenue.by_product(db, user, [item['id'] for item in items], window, provider)
    for item in items:
        item['lost_revenue'] = jsonable_encoder(loss[item['id']])
    result['data']['lost_revenue'] = jsonable_encoder({'period': window.model_dump(), 'total': total})
    return result


@router.post('/task', response_model=TaskDetail, status_code=201, dependencies=[Depends(require('procurement.read'))])
def create_task(body: s.SupplyTask, user=Depends(require('tasks.write')), db=Depends(db_session)):
    from ...services import platform_tasks
    from ...services.audit import log
    selected = set(body.sku_ids)
    rows = [row for row in recommendations(user, db)['items'] if row['id'] in selected]
    if len(rows) != len(selected):
        raise HTTPException(404, 'Товар недоступен в рекомендациях')
    task = platform_tasks.create(db, user, TaskCreate(
        title=f'Пополнение склада · {len(rows)} поз.', role=body.role,
        due_on=body.due_on, sku_id=rows[0]['id'] if len(rows) == 1 else None))
    # Preserve every selected line and its uncertainty, without inventing order quantities.
    lines = [f"{row['code']} · {row['name']} · количество: {row['quantity'] if row['quantity'] is not None else 'нет данных'}"
             f" · поставщик: {row['supplier_name'] or 'нет данных'}"
             + (f" · {row['reason']}" if row.get('reason') else '') for row in rows]
    log(db, user, 'task.comment_added', {'id': task['id'], 'text': '\n'.join(lines), 'version': task['version']})
    db.flush()
    result = platform_tasks.detail(db, user, platform_tasks.get(db, user, task['id']))
    db.commit()
    return result


@router.get('/stock', response_model=s.SupplyStockScreen)
def stock(provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all', user=Depends(require('catalog.read')), db=Depends(db_session)):
    result = cached(db, user, 'stock', lambda: screen(stock_v2.overview(db, user, provider)), provider)
    detail.annotate(db, user, result['data'], 'stock')
    return result


@router.get('/warehouse', response_model=s.SupplyScreen)
def warehouse(user=Depends(require('catalog.read')), db=Depends(db_session)):
    data = onec_stock.overview(db, user['tenant_id'])
    data['freshness'] = onec_stock.warehouse_freshness(db, user['tenant_id'])
    data['automatic_status'] = onec_stock.freshness(db, user['tenant_id'])['status']
    return screen(detail.annotate(db, user, data, 'warehouse'))


@router.get('/wb', response_model=s.SupplyScreen)
def wb(days: int | None = Query(None, ge=1, le=180), user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services import calc_settings
    default = calc_settings.get(db, user['tenant_id'], 'stock.wb_ship_days', 'wb')
    if days is not None and days not in (*wb_stock_v2.DAYS, default):
        raise HTTPException(422, 'Выберите доступный горизонт запаса WB')
    result = cached(db, user, 'wb-stock', lambda: screen(wb_stock_v2.report(db, user, days)), days)
    detail.annotate(db, user, result['data'], 'wb')
    return result


@router.get('/stuck', response_model=s.SupplyScreen)
def stuck(user=Depends(require('catalog.read')), db=Depends(db_session)):
    return cached(db, user, 'stuck', lambda: screen(stuck_v2.report(db, user)))


@router.get('/turnover', response_model=s.SupplyScreen)
def turnover(period: str = Query('30d', max_length=32), provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
             threshold: int = Query(90, ge=1, le=730), user=Depends(require('catalog.read')), db=Depends(db_session)):
    from ...services import insight_analyses, platform_core
    window = platform_core.period(period, db, user)
    result = cached(db, user, 'turnover-a7', lambda: screen(insight_analyses.turnover(db, user, window, provider, threshold)), period, provider, threshold)
    detail.annotate(db, user, result['data'], 'turnover')
    result['data']['period'] = window.model_dump(mode='json')
    return result


@router.get('/ozon-regions', response_model=s.SupplyScreen)
def ozon_regions(days: int = Query(28), user=Depends(require('catalog.read')), db=Depends(db_session)):
    horizon(days)
    result = cached(db, user, 'ozon-regions', lambda: screen(shipments_v2.plan(db, user, days)), days)
    detail.annotate(db, user, result['data'], 'ozon')
    return result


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
