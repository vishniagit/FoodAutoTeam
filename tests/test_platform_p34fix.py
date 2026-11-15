"""P34fix: accounting bases, dated stock and P1 chart contracts, fully offline."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.report_models import FactSKUDay
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.security import actor
from apps.api.services import facts_v3, money_v2, platform_myday
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401


def test_registry_detail_channels_and_trend_use_sales_not_accrual(client, populated, engine):
    with Session(engine) as db:
        for fact in db.scalars(select(FactSKUDay).where(FactSKUDay.sku_id == 'sku')):
            fact.revenue_operational = Decimal('123.45')
        db.commit()
    product = next(r for r in client.get('/v3/products').json()['items'] if r['id'] == 'sku')
    assert Decimal(product['revenue']['value']) == Decimal('123.45')*30*3
    assert all(Decimal(r['revenue']['value']) == Decimal('123.45')*30 for r in product['channels'])
    assert any(Decimal(r['metrics']['revenue']['known_value']) == Decimal('123.45')*7*3 for r in product['sparkline'])
    detail = client.get('/v3/products/sku').json()
    assert detail['product']['revenue'] == product['revenue']
    assert all(Decimal(p['metrics']['revenue']['known_value']) == Decimal('123.45') for p in detail['daily'] if p['metrics']['revenue']['known_value'] is not None)
    assert Decimal(detail['economics']['revenue']['known_value']) == Decimal('100.01')*30*3


def test_stock_snapshot_keeps_stale_zero_missing_and_unknown_units_distinct(client, populated, engine):
    old = datetime(2026, 11, 1, tzinfo=timezone.utc)
    with Session(engine) as db:
        for p in ('wb', 'ozon', 'ym'):
            if p != 'wb':
                db.add(Fact(tenant_id='pa1', account_id=p, kind='stocks', source_id='stock-'+p, external_sku='1',
                    day=date(2026, 11, 1), category='quantity', amount=0, quantity=0, raw={}, payload_hash='h', job_id='none', updated_at=old))
        for fact in db.scalars(select(Fact).where(Fact.kind == 'stocks')): fact.updated_at = old
        db.get(SKU, 'empty').stock = 999  # A catalog field is not stock evidence.
        db.commit()
    rows = {r['id']: r for r in client.get('/v3/products').json()['items']}
    assert rows['sku']['stock']['value'] == '3'
    assert rows['sku']['stock_stale'] and rows['sku']['stock_as_of'].startswith('2026-11-01')
    assert 'устарел' in rows['sku']['stock']['reason']
    assert rows['empty']['stock']['value'] is None and rows['empty']['stock']['known_value'] is None
    with Session(engine) as db:
        db.get(Offer, 'offer-ozon').confirmed_by = None
        db.commit()
    row = next(r for r in client.get('/v3/products').json()['items'] if r['id'] == 'sku')
    assert row['stock']['value'] is None and row['stock']['known_value'] is None


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_day_total_line_and_weekly_movers_keep_authority(client, populated, role):
    app.dependency_overrides[actor] = lambda: user(role)
    data = client.get('/v3/myday').json()
    assert len(data['revenue_60d_total']) == 60
    last = data['revenue_60d_total'][-1]
    assert Decimal(last['metrics']['units']['value']) == 6
    if role == 'head':
        assert Decimal(last['metrics']['revenue']['value']) == Decimal('300.03')
        groups = data['pnl']['groups']
        if groups:
            assert len(groups) == 5
            assert sum((Decimal(g['known_value']) for g in groups[:4] if g['known_value'] is not None), Decimal(0)) == Decimal(groups[-1]['known_value'])
    else:
        assert last['metrics']['revenue']['value'] is None
        assert last['metrics']['revenue']['known_value'] is None
        assert data['pnl']['groups'] == []


def test_mini_pnl_uses_expanded_contributing_rows_and_includes_other_income():
    rows = [dict(code='sales', group='revenue', amount='100.01', sign=1, complete=True),
            dict(code='other_income', group='revenue', amount='0.02', sign=1, complete=True),
            dict(code='parent', group='company', amount='999', sign=-1, complete=True, contributing=False),
            dict(code='child', group='company', amount='5.01', sign=-1, complete=True),
            dict(code='taxes', group='tax', amount='10', sign=-1, complete=True)]
    data = {'rows': rows, 'totals': [dict(key='before_tax', draft_amount='95.02', complete=False,
        row_codes=['sales', 'other_income', 'child'])]}
    groups = platform_myday.pnl_groups(data)
    assert groups[0]['value'] == '100.03' and groups[1]['value'] is None
    assert groups[3]['value'] == '-5.01' and groups[4]['known_value'] == '95.02'
    assert platform_myday.pnl_groups({'rows': [{**r, 'amount': None} for r in rows],
        'totals': [{**data['totals'][0], 'draft_amount': '0'}]}) == []


@pytest.mark.parametrize('amounts', [('100.01', '100.01'), ('100.014001', '100.004001')])
def test_wb_monthly_projection_preserves_cents_when_a_mixed_window_switches_source(engine, amounts):
    with Session(engine) as db:
        db.add(Account(id='wb', tenant_id='pa1', provider='wb', account_key='test', label='WB', secret_ref='unused'))
        db.add(SKU(id='sku', tenant_id='pa1', code='SKU', name='Товар', category='Еда', price=1, cost=0, stock=0))
        db.add(Offer(id='offer', tenant_id='pa1', account_id='wb', external_sku='123', sku_id='sku', unit_factor=1, confirmed_by='person'))
        for kind in ('finance', 'sales'):
            db.add(Job(id=kind, tenant_id='pa1', account_id='wb', stream_id=kind, kind=kind, since=date(2026, 10, 1),
                until=date(2026, 10, 31) if kind == 'finance' else date(2026, 11, 13), status='done', next_attempt_at=old_now()))
        for i in range(2):
            day = date(2026, 10, 15)+timedelta(days=i)
            raw = {'nmId': 123, 'docTypeName': 'Продажа', 'sellerOperName': 'Продажа', 'quantity': 1,
                   'retailPriceWithDisc': amounts[i], 'forPay': '80.00'}
            db.add(Fact(tenant_id='pa1', account_id='wb', kind='finance', source_id='fin'+str(i), external_sku='123', day=day,
                category='sale', quantity=1, amount=100, raw=raw, payload_hash='h', job_id='finance'))
            db.add(Fact(tenant_id='pa1', account_id='wb', kind='sales', source_id='sale'+str(i), external_sku='123', day=day,
                category='sale', quantity=1, amount=Decimal('100.02'), raw={'forPay': '80'}, payload_hash='h', job_id='sales'))
        db.commit()
        facts_v3.rebuild(db, 'pa1', date(2026, 10, 15), date(2026, 11, 13)); db.commit()
        facts = list(db.scalars(select(FactSKUDay).where(FactSKUDay.sku_id == 'sku')))
        expected = sum(map(Decimal, amounts), Decimal(0))
        assert sum((f.revenue for f in facts), Decimal(0)) == expected
        assert sum((f.revenue_operational for f in facts), Decimal(0)) == Decimal('200.04')
        oct_finance = money_v2.finance(db, user(), date(2026, 10, 1), date(2026, 10, 31))
        assert Decimal(oct_finance['providers'][0]['revenue']) == expected
        mixed = money_v2.finance(db, user(), date(2026, 10, 15), date(2026, 11, 13))
        assert Decimal(mixed['providers'][0]['revenue']) == Decimal('200.04')
        assert facts[0].source['basis'] == 'calendar_month'
        assert facts[0].source['finance_window'] == {'since': '2026-10-01', 'until': '2026-10-31'}


def old_now():
    return datetime(2026, 11, 14, tzinfo=timezone.utc)
