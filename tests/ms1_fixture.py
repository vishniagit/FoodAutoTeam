"""Synthetic SKU captures shared by MS1 tests and the offline UI stand."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from apps.api.marketplace_analytics_models import MarketplaceStockDay
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceJob, MarketplaceOffer, MarketplaceAccount
from apps.api.models import SKU, now
from apps.api.mp_action_models import MPAction
from apps.api.report_models import BITS, FactSKUDay
from apps.api.services import marketplace_work
from apps.api.services.marketplace_reports import today
from apps.api.unit_sync_models import FFNorm
from apps.api.workspace_models import Idea

TENANT = 'pa1'
IDEA = 'ms1-test-idea'


@pytest.fixture(params=[date(2026, 11, 30), date(2026, 12, 1)], ids=['month-end', 'month-start'])
def ms1_day(request):
    return request.param


def freeze_clock(monkeypatch, day):
    from apps.api.services import platform_core, product_pulse, sku_unit_calculator

    monkeypatch.setattr(platform_core, 'now', lambda: datetime.combine(day, time(12), timezone.utc))
    monkeypatch.setattr(product_pulse, 'today', lambda: day)
    monkeypatch.setattr(sku_unit_calculator, 'today', lambda: day)


def job(db, account, kind, since, until, key):
    record = MarketplaceJob(id=key, tenant_id=TENANT, account_id=account, stream_id=f'{account}-{kind}',
                            kind=kind, status='done', since=since, until=until, next_attempt_at=now())
    db.add(record)
    return record


def capture(db, end, card_counts, *, key):
    account = db.get(MarketplaceAccount, 'wb')
    record = job(db, account.id, 'funnel', end, end+timedelta(days=1), key)
    db.flush()
    period = {'start': str(end-timedelta(days=6)), 'end': str(end)}
    marketplace_work.capture_funnel(db, record, account, [
        {'product': {'nmId': sku, 'vendorCode': f'wb-{sku}'}, 'statistic': {
            'selected': {'period': period, 'viewCount': opens * 2, 'openCount': opens, 'cartCount': 15, 'orderCount': 9,
                         'orderSum': '1024.99', 'buyoutCount': 8},
            'past': {'period': {'start': str(end-timedelta(days=13)), 'end': str(end-timedelta(days=7))},
                     'openCount': 100, 'cartCount': 20, 'orderCount': 12}}}
        for sku, opens in card_counts])
    db.flush()


def seed_previous_pulse(db, since):
    end = since + timedelta(days=27)
    sales = job(db, 'wb', 'sales', since, end, 'ms1-prior-sales')
    orders = job(db, 'wb', 'orders', since, end, 'ms1-prior-orders')
    ads = job(db, 'wb', 'ads', since, end, 'ms1-prior-ads')
    reviews = job(db, 'wb', 'reviews', since, end, 'ms1-prior-reviews')
    db.flush()
    for offset in range(28):
        day = since + timedelta(days=offset)
        available = offset >= 7
        db.add(MarketplaceStockDay(tenant_id=TENANT, account_id='wb', provider='wb', offer_key='1', sku_id='sku',
                                   day=day, stock_end=8 if available else 0, in_stock=available))
        if available:
            marketplace_work.save_fact(db, sales, f'sale-{day}', '1', day, 'sale', Decimal('285.00'), 1, {})
        marketplace_work.save_fact(db, orders, f'order-{day}', '1', day, 'ordered', None, 2,
                                   {'priceWithDisc': '285.00', 'finishedPrice': '262.00'})
    marketplace_work.save_fact(db, ads, 'ad-prior', '1', end, 'campaign', Decimal('180.00'), 2, {})
    marketplace_work.save_fact(db, reviews, 'review-prior', '1', end, 'review', None, 3, {})


def seed(db, *, end=None):
    end = end or today()-timedelta(days=1)
    start = end-timedelta(days=27)
    # This scenario owns the WB sales for its offer and window. PA1's generic
    # fixture also plants a sale on 13 November.
    db.execute(delete(MarketplaceFact).where(MarketplaceFact.tenant_id == TENANT,
        MarketplaceFact.account_id == 'wb', MarketplaceFact.external_sku == '1',
        MarketplaceFact.kind == 'sales', MarketplaceFact.day.between(start, end)))
    sku = db.get(SKU, 'sku')
    sku.name = 'Овсяные батончики с яблоком и корицей в большой семейной упаковке для ежедневных завтраков'
    sku.category = 'Еда'
    db.get(SKU, 'empty').name = 'Товар без наблюдений'
    second = SKU(id='one-week', tenant_id=TENANT, code='one-week', name='Товар с одним снимком воронки', category='Еда',
                 stock=0, price=0, cost=0, status='active')
    db.add(second)
    db.add(MarketplaceOffer(tenant_id=TENANT, account_id='wb', external_sku='3', article='wb-3',
        sku_id=second.id, name=second.name, unit_factor=1, confirmed_by='fixture'))
    db.add(Idea(id=IDEA, tenant_id=TENANT, title='Яблочная гранола в семейной упаковке', concept='Тестовая идея',
                category='Еда', price=Decimal('600'), cost=Decimal('200'), fees_pct=Decimal('10'),
                min_margin_pct=Decimal('15'), components={}))
    sales = job(db, 'wb', 'sales', start-timedelta(days=7), end, 'ms1-sales')
    order = job(db, 'wb', 'orders', start, end, 'ms1-orders')
    ads = job(db, 'wb', 'ads', start, end, 'ms1-ads')
    reviews = job(db, 'wb', 'reviews', start, end, 'ms1-reviews')
    db.flush()
    # 12 known in-stock days (24 units at 301.01); 16 observed stockouts.
    for offset in range(28):
        day = start+timedelta(days=offset)
        available = offset < 12
        db.add(MarketplaceStockDay(tenant_id=TENANT, account_id='wb', provider='wb', offer_key='1', sku_id=sku.id,
                                  day=day, stock_end=18 if available else 0, in_stock=available))
        if available:
            marketplace_work.save_fact(db, sales, f'sale-{day}', '1', day, 'sale', Decimal('602.02'), 2,
                                       {'finishedPrice': '275.58'})
        marketplace_work.save_fact(db, order, f'order-{day}', '1', day, 'ordered', None, 3 if offset == 0 else 1,
                                   {'priceWithDisc': '309.10', 'finishedPrice': '271.22'})
    for offset in range(4):
        db.add(MarketplaceStockDay(tenant_id=TENANT, account_id='wb', provider='wb', offer_key='3', sku_id=second.id,
                                   day=start+timedelta(days=offset), stock_end=4, in_stock=True))
    marketplace_work.save_fact(db, ads, 'ad-1', '1', start+timedelta(days=10), 'campaign', Decimal('240.00'), 2, {})
    marketplace_work.save_fact(db, reviews, 'review-1', '1', end, 'review', None, 4, {})
    marketplace_work.save_fact(db, reviews, 'review-2', '1', start, 'review', None, 5, {})
    marketplace_work.save_fact(db, reviews, 'review-3', '1', start, 'review', None, 3, {})
    db.add(MPAction(tenant_id=TENANT, provider='wb', kind='promo_join', subject=sku.id, payload={},
                    preview={}, status='done', finished_at=datetime.combine(end, time(12), timezone.utc), created_by='fixture'))
    db.add(MPAction(tenant_id=TENANT, provider='wb', kind='price', subject=sku.id, payload={},
                    preview={}, status='done', finished_at=datetime.combine(end, time(12), timezone.utc), created_by='fixture'))
    db.add(FFNorm(tenant_id=TENANT, sku_id=sku.id, month=start.replace(day=1), normative=Decimal('13.09'),
                  source_id='workbook', run_id='batch', identity_key='ms1', revision=1, basis={}))
    for day in (start, end):
        row = db.scalar(select(FactSKUDay).where(FactSKUDay.tenant_id == TENANT,
                        FactSKUDay.account_id == 'wb', FactSKUDay.day == day, FactSKUDay.offer == '1'))
        if row is None:
            row = FactSKUDay(tenant_id=TENANT, day=day, account_id='wb', provider='wb', offer='1', grain='offer', sku_id=sku.id)
            db.add(row)
        row.complete_mask = sum(BITS[key] for key in ('units', 'revenue', 'revenue_operational', 'commission', 'logistics'))
        row.units, row.revenue, row.revenue_operational = 2, Decimal('602.02'), Decimal('602.02')
        row.commission, row.logistics = Decimal('90.30'), Decimal('81.10')
    for row in db.scalars(select(FactSKUDay).where(FactSKUDay.tenant_id == TENANT,
        FactSKUDay.account_id == 'wb', FactSKUDay.sku_id == sku.id, FactSKUDay.grain == 'offer')):
        row.commission = row.revenue*Decimal('.15')
        row.logistics = row.units*Decimal('40.55')
    db.execute(delete(MarketplaceFact).where(MarketplaceFact.tenant_id == TENANT,
        MarketplaceFact.account_id == 'wb', MarketplaceFact.kind == 'funnel'))
    capture(db, end-timedelta(days=7), [(1, 110)], key='ms1-funnel-old')
    capture(db, end, [(1, 80), (3, 50)], key='ms1-funnel-new')
    return start, end
