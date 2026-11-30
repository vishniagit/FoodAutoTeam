"""Retained finance totals include historical general expenses."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import now
from apps.api.opex_models import OpexEntry
from test_api import client, login


def create_expense(day='2026-01-15', amount='123.45', category='Аренда', deleted=False):
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo', day=date.fromisoformat(day), amount=Decimal(amount),
                         category=category, created_by='fixture', deleted_at=now() if deleted else None))
        db.commit()


def finance_fixture(client, cost):
    from test_money_v2 import seed
    from apps.api.models import SKU
    end = date(2026, 1, 31)
    sku = seed([('wb', 'sales', '123', end, 'sale', Decimal('100'), 1, {'forPay': '80.00'})], end-timedelta(days=30), end)
    with Session(app.state.engine) as db:
        db.get(SKU, sku).cost = cost if cost is not None else Decimal(0)
        db.commit()
    return {'since': '2026-01-01', 'until': '2026-01-31'}


def test_finance_subtracts_only_active_expenses_within_inclusive_period(client):
    login(client)
    params = finance_fixture(client, Decimal('20'))
    create_expense(day=params['since'], amount='10.11')
    create_expense(day=params['until'], amount='20.22', category='Сервисы')
    create_expense(day='2025-12-31', amount='999.99')
    create_expense(day='2026-02-01', amount='999.99')
    create_expense(amount='500.00', deleted=True)
    result = client.get('/v2/finance/overview', params=params).json()['total']
    assert Decimal(result['profit']) == 60
    assert result['opex_count'] == 2 and result['opex'] == '30.33' and result['profit_after_opex'] == '29.67'


def test_unknown_profit_and_empty_journal_stay_unknown(client):
    login(client)
    params = finance_fixture(client, None)
    report = client.get('/v2/finance/overview', params=params).json()['total']
    assert report['opex_count'] == 0 and report['opex'] is None and report['profit_after_opex'] is None
    create_expense()
    report = client.get('/v2/finance/overview', params=params).json()['total']
    assert report['opex'] == '123.45' and report['profit'] is None and report['profit_after_opex'] is None
