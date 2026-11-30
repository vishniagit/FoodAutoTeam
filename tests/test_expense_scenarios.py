"""Synthetic financial ledgers: exact plan deltas, no external writes."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from test_api import client, login
from test_expense_structure import setup, START, END
from test_money_v2 import seed, money as source_money
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceAccount as Account, MarketplaceOffer as Offer
from apps.api.calculation_models import CalculationRecord
from apps.api.security import actor
from apps.api.services.expense_scenarios import project

ROOT = '/v2/finance/unit-economics'
PARAMS = {'since': str(START), 'until': str(END), 'provider': 'wb'}


def source(client, **options):
    identity = setup(client, marketplace_ads=True, **options)
    with Session(app.state.engine) as db:
        fact = db.scalar(select(Fact).where(Fact.kind == 'finance', Fact.raw['sellerOperName'].as_string() == 'Продажа'))
        fact.raw = {**fact.raw, 'acquiringFee': '20'}
        db.commit()
    return identity


def body(**overrides):
    return {'expected_id': None, 'request_key': str(uuid4()), 'effective_on': '2027-01-01',
            'source_ref': 'Synthetic future conditions', 'overrides': overrides}


def read(client, mode='fact'):
    response = client.get(ROOT, params={**PARAMS, 'mode': mode})
    assert response.status_code == 200, response.text
    return response.json()


def row(report, identity):
    return next(r for r in report['items'] if r['id'] == identity and r['provider'] == 'wb')


def test_yandex_without_settlement_and_negative_net_units_are_not_estimable():
    item = {'revenue': '1000', 'units': 1, 'expense_groups': {'commission': '200'}, 'fees_complete': False,
            'payout_known': False, 'payout': '0', 'cogs': '100'}
    plan = {'overrides': {'commission_pct': '35'}}
    result = project(item, plan, mode='plan', complete=True, ads_allowed=True)
    assert result['state'] == 'blocked' and result['payout'] is None and result['profit'] is None
    assert all(d['amount'] is None for d in result['details'])
    item.update(revenue='-1000', units=-1, fees_complete=True, payout_known=True)
    assert project(item, plan, mode='plan', complete=True, ads_allowed=True)['state'] == 'blocked'


def test_ozon_service_correction_is_classified_and_reconciles_with_its_sign():
    from apps.api.services.money_v2 import ozon_operations
    raw = {'total_amount': {'amount': '8658'}, 'non_item_fee': {'type_id': 57, 'accrued': {'amount': '8658'}}}
    total, parts, sold = ozon_operations(raw)
    assert total == 8658 and parts == [('', 'compensation', Decimal('8658'))] and sold == []
    raw['total_amount']['amount'] = '-10'; raw['non_item_fee']['accrued']['amount'] = '-10'
    assert ozon_operations(raw)[1] == [('', 'compensation', Decimal('-10'))]
