"""Offer identity, dated scenarios, optimistic saves and closed P&L invariants."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.calculation_models import CalculationRecord, ProductCostVersion
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.opex_models import CashPolicy
from apps.api.pnl_models import PnlMonth, PnlRevision
from apps.api.security import actor
from apps.api.calculation_schemas import CalculationCostInput
from apps.api.services import calculation_center, cost_impact, pnl, product_economics

ROOT = '/v2/finance/economics'
TODAY = date(2026, 10, 30)


@pytest.fixture
def economy(client, monkeypatch):
    monkeypatch.setattr(calculation_center, 'business_today', lambda *_: TODAY)
    monkeypatch.setattr(pnl, 'today', lambda: TODAY)
    login(client)
    with Session(app.state.engine) as db:
        sku = SKU(tenant_id='demo', code='ECO-1', name='Тестовый товар', category='Тест', stock=0,
            cost=Decimal('100'), price=Decimal('0'), channels=['WB'], status='active')
        db.add(sku); db.flush()
        ids = []
        for n, factor, price in [(1, 2, 1000), (2, 1, 2000)]:
            account = Account(tenant_id='demo', provider='wb', account_key='economy-'+str(n), label='Кабинет '+str(n), secret_ref='synthetic')
            db.add(account); db.flush()
            offer = Offer(tenant_id='demo', account_id=account.id, external_sku='123', sku_id=sku.id,
                unit_factor=factor, confirmed_by='synthetic', article='ECO-1', name=sku.name)
            job = Job(tenant_id='demo', account_id=account.id, stream_id='synthetic', kind='finance',
                since=date(2026,10,1), until=date(2026,10,29), status='done', next_attempt_at=now())
            db.add_all([offer, job]); db.flush()
            raw = {'nmId':123, 'docTypeName':'Продажа', 'sellerOperName':'Продажа', 'quantity':1,
                'retailPriceWithDisc':str(price), 'forPay':str(Decimal(price)*Decimal('.7')), 'deliveryService':'80'}
            db.add(Fact(tenant_id='demo', account_id=account.id, kind='finance', source_id='sale', external_sku='123',
                day=date(2026,10,10), category='sale', amount=None, quantity=1, raw=raw, payload_hash='f'*64, job_id=job.id))
            db.add(Fact(tenant_id='demo', account_id=account.id, kind='prices', source_id='price', external_sku='123',
                day=TODAY, category='price', amount=Decimal(price), quantity=None, raw={}, payload_hash='a'*64, job_id='price-job'))
            ids.append(offer.id)
        db.add(CashPolicy(tenant_id='demo', ads_source='marketplace'))
        db.add(PnlMonth(tenant_id='demo', month=date(2026,10,1), settings={'tax_regime':'Подтверждено', 'vat_status':'not_payer'}))
        db.commit()
        return sku.id, ids


def inputs(offer_id, **changes):
    return {'month':'2026-10', 'name':'План октября', 'items':[{'offer_id':offer_id, 'units':31, 'conditions':[], 'distribution':[]}],
        'general_expenses':[{'code':code, 'amount':'50' if code=='company_opex' else '0', 'note':'Подтверждённое основание'} for code in sorted(product_economics.GENERAL)],
        'adjustments':[{'code':'sales', 'amount':'100', 'note':'Дополнительный заказ'}], **changes}


def compare(client, body):
    user = {'id': 'demo:head', 'tenant_id': 'demo', 'roles': ['head'], 'demo': True}
    with Session(client.app.state.engine) as db:
        return product_economics.preview(db, user, product_economics.ScenarioInput.model_validate(body))


def save(client, body, preview=None, **kwargs):
    result = preview or compare(client, body)
    payload = {'inputs':body, 'preview_hash':result['preview_hash'], 'request_key':str(uuid4()), **kwargs}
    response = client.post(ROOT+'/scenarios', json=payload)
    assert response.status_code == 201, response.text
    return response.json(), payload


def test_cold_product_economics_matches_the_full_snapshot(client, economy):
    sku, _ = economy
    user = {'id': 'demo:admin', 'tenant_id': 'demo', 'roles': ['admin'], 'demo': True}
    with Session(app.state.engine) as db:
        scoped = product_economics.sources(db, user, '2026-10', sku_id=sku)['items']
        full = product_economics.sources(db, user, '2026-10')['items']
    assert scoped
    keys = ('offer_id', 'provider', 'price', 'unit_cost', 'expenses', 'profit', 'margin', 'price_fresh')
    project = lambda rows: [{**{key: row[key] for key in keys}, 'complete': row['history']['complete']}
                            for row in rows if row['sku_id'] == sku]
    assert project(scoped) == project(full)
    assert all(row['profit'] and row['history']['complete'] for row in scoped)


def test_first_dated_edit_preserves_registered_historical_cost(client,economy):
    sku,offers=economy
    params={'since':'2026-10-01','until':'2026-10-29'}
    before=client.get('/v2/finance/overview',params=params).json()
    body={'expected_version':0,'effective_on':'2026-10-16','state':'confirmed','unit':'ед. каталога','source_ref':'Новая цена поставщика',
        'request_key':str(uuid4()),'lines':[{'kind':'product','label':'Товар','quantity':'1','unit_price':'150','unit':'ед.','source_ref':'Новая цена поставщика'}]}
    user = {'id': 'demo:head', 'tenant_id': 'demo', 'roles': ['head'], 'demo': True}
    with Session(client.app.state.engine) as db:
        impact=cost_impact.preview(db, user, sku, CalculationCostInput.model_validate(body))
    assert impact['periods']==[]
    result=client.post(f'/v3/costs/{sku}/versions',json={**body,'impact_hash':impact['preview_hash']})
    assert result.status_code==200,result.text
    after=client.get('/v2/finance/overview',params=params).json()
    assert before['total']['cogs']==after['total']['cogs']
    assert before['total']['profit']==after['total']['profit']
    plan=compare(client,inputs(offers[0]))
    assert plan['items'][0]['totals']['unit_cost']=='7800.00'
    assert plan['items'][0]['now']['unit_cost']=='300.00'
