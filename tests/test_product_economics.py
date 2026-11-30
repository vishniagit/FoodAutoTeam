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
from apps.api.services import calculation_center, pnl, product_economics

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
    response = client.post(ROOT+'/compare', json=body)
    assert response.status_code == 200, response.text
    return response.json()


def save(client, body, preview=None, **kwargs):
    result = preview or compare(client, body)
    payload = {'inputs':body, 'preview_hash':result['preview_hash'], 'request_key':str(uuid4()), **kwargs}
    response = client.post(ROOT+'/scenarios', json=payload)
    assert response.status_code == 201, response.text
    return response.json(), payload


def test_current_offer_prices_costs_and_financial_reports_are_separate(client, economy):
    sku, offers = economy
    response = client.get(ROOT, params={'month':'2026-10'})
    assert response.status_code == 200, response.text
    rows = {r['offer_id']:r for r in response.json()['items']}
    first, second = (rows[o] for o in offers)
    assert first['account'] != second['account'] and first['external_sku'] == second['external_sku']
    assert first['unit_cost'] == '200.00' and second['unit_cost'] == '100.00'
    assert first['expenses'] == '380.00' and first['profit'] == '420.00'
    assert second['expenses'] == '680.00' and second['profit'] == '1220.00'
    assert first['actual']['profit'] is None  # monthly fact is not fully loaded
    assert first['history']['average_sale_price'] == '1000.00'
    assert first['history']['units'] == '1' and first['price_day'] == str(TODAY)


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


def test_price_preview_uses_same_logistics_and_offer_basis(client,economy,monkeypatch):
    from apps.api.services import price_preview_v2
    monkeypatch.setattr(price_preview_v2,'moscow_today',lambda:TODAY)
    sku,offers=economy
    result=client.get('/v2/sales/prices/'+sku+'/preview')
    assert result.status_code==200,result.text
    rows={r['offer_id']:r for r in result.json()['channels']}
    first=rows[offers[0]]
    payout=Decimal(first['current_price'])*Decimal(first['realised'])*Decimal(first['keep'])-Decimal(first['fixed'])
    assert payout==620 and payout-Decimal(first['cost'])==420
    assert first['includes_logistics'] and len(rows)==2


def test_tax_settings_are_required_and_bank_advertising_is_not_deducted_twice(client,economy):
    _,offers=economy
    with Session(app.state.engine) as db:
        db.scalar(select(PnlMonth)).settings={}
        policy=db.scalar(select(CashPolicy));policy.ads_source='bank'
        offer=db.get(Offer,offers[0])
        fact=db.scalar(select(Fact).where(Fact.kind=='finance',Fact.account_id==offer.account_id))
        fact.raw={**fact.raw,'deduction':'100','bonusTypeName':'WB Продвижение'}
        db.commit()
    result=compare(client,inputs(offers[0]))
    assert result['items'][0]['now']['profit']=='420.00'  # bank ads supplied separately
    assert next(r for r in result['pnl']['rows'] if r['code']=='taxes')['plan'] is None
    assert not result['pnl']['tax_settings_confirmed']


def test_unresolved_advertising_points_to_policy_instead_of_reloading_complete_report(client,economy):
    with Session(app.state.engine) as db:
        db.scalar(select(CashPolicy)).ads_source='unresolved'
        db.commit()
    result=client.get(ROOT,params={'month':'2026-10'})
    assert result.status_code==200,result.text
    item=next(row for row in result.json()['items'] if row['offer_id']==economy[1][0])
    assert item['profit'] is None and item['expenses'] is None
    assert {'label':'Выбрать источник рекламы','href':'/finance'} in item['actions']
    assert not any(action['label']=='Загрузить отчёт' for action in item['actions'])


def test_reference_window_uses_latest_contiguous_28_loaded_days(client,economy):
    _,offers=economy
    with Session(app.state.engine) as db:
        account=db.get(Offer,offers[0]).account_id
        job=db.scalar(select(Job).where(Job.account_id==account));job.since=date(2026,9,1);job.until=date(2026,9,28)
        db.scalar(select(Fact).where(Fact.account_id==account,Fact.kind=='finance')).day=date(2026,9,10)
        db.add(Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind='finance',since=date(2026,10,29),until=date(2026,10,29),status='done',next_attempt_at=now()))
        db.commit()
    result=client.get(ROOT,params={'month':'2026-10'}).json()
    row=next(i for i in result['items'] if i['offer_id']==offers[0])
    assert row['history']['since']=='2026-09-01' and row['history']['until']=='2026-09-28'
    assert row['history']['complete']


def test_yandex_fact_stays_unknown_but_explicit_expense_basis_supports_planning(client,economy):
    _,offers=economy
    with Session(app.state.engine) as db:
        db.get(Account,db.get(Offer,offers[0]).account_id).provider='ym';db.commit()
    row=next(i for i in client.get(ROOT,params={'month':'2026-10'}).json()['items'] if i['offer_id']==offers[0])
    assert row['profit'] is None and row['actual']['profit'] is None
    body=inputs(offers[0]);body['items'][0]['conditions']=[{'effective_on':'2026-10-01','expenses':{'percent':'30','per_unit':'80','source_ref':'Договор и оценка доставки ЯМ'}}]
    result=compare(client,body)
    assert result['items'][0]['totals']['profit']=='13020.00'
    assert 'Оценка' in result['items'][0]['expense_basis']


def test_dated_cost_plan_daily_split_pnl_and_driver_reconciliation(client, economy):
    sku, offers = economy
    body = inputs(offers[0])
    body['items'][0]['conditions'] = [{'effective_on':'2026-10-16', 'unit_cost':'300', 'price':'1100'}]
    result = compare(client, body)
    item = result['items'][0]
    assert item['totals']['price'] == '32600.00'
    assert item['totals']['unit_cost'] == '7800.00'  # 15 × 200 + 16 × 300
    assert item['totals']['expenses'] == '12260.00'
    assert item['totals']['profit'] == '12540.00'
    assert sum(Decimal(item['drivers'][k]) for k in ['price','cost','expenses','quantity']) == Decimal(item['drivers']['month'])
    rows = {r['code']:r for r in result['pnl']['rows']}
    assert rows['sales']['plan'] == '32700.00' and rows['sales']['calculated'] == '32600.00'
    assert next(t for t in result['pnl']['totals'] if t['key']=='net_profit')['plan'] == '12590.00'
    assert result['pnl']['complete']
    saved, _ = save(client, body, result)
    with Session(app.state.engine) as db:
        assert db.get(SKU, sku).cost == 100
        assert db.scalar(select(func.count(ProductCostVersion.id))) == 0
        assert db.scalar(select(func.count(Fact.id))) == 4
    plan = client.get('/pnl/2026-10/product-plan', params={'revision_id':saved['id']})
    assert plan.status_code == 200, plan.text
    assert plan.json()['actual_through'] == '2026-10-29'
    assert plan.json()['remaining_product_forecast'] == '780.00'
    assert client.get('/pnl/2026-11/product-plan', params={'revision_id':saved['id']}).status_code == 422


def test_source_refresh_does_not_overwrite_revision_cas_copy_and_retry(client, economy):
    _, offers = economy
    body = inputs(offers[0])
    saved, command = save(client, body)
    assert client.post(ROOT+'/scenarios', json=command).json()['unchanged']
    with Session(app.state.engine) as db:
        price = db.scalar(select(Fact).where(Fact.kind=='prices', Fact.account_id==db.get(Offer, offers[0]).account_id))
        price.amount = Decimal('1200'); price.revision += 1
        db.commit()
    listed = client.get(ROOT+'/scenarios', params={'month':'2026-10'}).json()['items'][0]
    assert listed['has_new_data'] and listed['snapshot'] == saved['snapshot']
    assert client.get(ROOT+'/scenarios/'+saved['id']).json()['snapshot'] == saved['snapshot']
    stale = {**command, 'request_key':str(uuid4()), 'scenario_id':saved['snapshot']['scenario_id'], 'expected_revision_id':saved['id']}
    assert client.post(ROOT+'/scenarios', json=stale).status_code == 409
    updated, _ = save(client, body, scenario_id=saved['snapshot']['scenario_id'], expected_revision_id=saved['id'])
    assert updated['snapshot']['revision'] == 2
    assert client.post(ROOT+'/scenarios', json={**stale,'preview_hash':updated['snapshot']['preview_hash']}).status_code == 409
    copied, _ = save(client, body, copied_from=saved['id'])
    assert copied['snapshot']['scenario_id'] != saved['snapshot']['scenario_id'] and copied['snapshot']['copied_from'] == saved['id']
    comparison=client.get(ROOT+'/scenarios/'+copied['id']+'/comparison',params={'baseline_id':saved['id']})
    assert comparison.status_code==200,comparison.text
    assert next(r for r in comparison.json()['rows'] if r['code']=='sales')['delta']=='6200.00'
    with Session(app.state.engine) as db:
        with pytest.raises(Exception):
            db.execute(text('UPDATE calculation_records SET fingerprint=:hash WHERE id=:id'), {'hash':'b'*64,'id':saved['id']})


@pytest.mark.parametrize('missing', ['cost','factor','price','finance'])
def test_unknown_basis_never_becomes_confirmed_profit(client, economy, missing):
    sku, offers = economy
    with Session(app.state.engine) as db:
        offer = db.get(Offer, offers[0])
        if missing == 'cost': db.get(SKU, sku).cost = Decimal(0)
        elif missing == 'factor': offer.unit_factor = None
        elif missing == 'price': db.scalar(select(Fact).where(Fact.kind=='prices',Fact.account_id==offer.account_id)).day = TODAY-timedelta(days=3)
        else: db.scalar(select(Job).where(Job.account_id==offer.account_id)).status = 'queued'
        db.commit()
    item = next(i for i in client.get(ROOT,params={'month':'2026-10'}).json()['items'] if i['offer_id']==offers[0])
    assert item['profit'] is None and item['actions']
    result = compare(client, inputs(offers[0]))
    assert result['items'][0]['totals']['profit'] is None
    assert next(t for t in result['pnl']['totals'] if t['key']=='net_profit')['plan'] is None


def test_future_cost_versions_and_explicit_estimates_do_not_promote_fact(client, economy):
    sku, offers = economy
    cost = {'expected_version':0,'effective_on':'2026-11-16','state':'planned','unit':'ед. каталога','source_ref':'План поставщика',
        'request_key':str(uuid4()),'lines':[{'kind':'product','label':'Товар','quantity':'1','unit_price':'150','unit':'ед.','source_ref':'План поставщика'}]}
    assert client.post('/calculation-center/products/'+sku+'/costs',json=cost).status_code == 201
    body = inputs(offers[0],month='2026-11')
    body['items'][0]['units'] = 30
    result = compare(client, body)
    assert result['items'][0]['totals']['unit_cost'] == '7500.00'
    with Session(app.state.engine) as db: assert db.get(SKU,sku).cost == 100


def test_first_dated_edit_preserves_registered_historical_cost(client,economy):
    sku,offers=economy
    params={'since':'2026-10-01','until':'2026-10-29'}
    before=client.get('/v2/finance/overview',params=params).json()
    body={'expected_version':0,'effective_on':'2026-10-16','state':'confirmed','unit':'ед. каталога','source_ref':'Новая цена поставщика',
        'request_key':str(uuid4()),'lines':[{'kind':'product','label':'Товар','quantity':'1','unit_price':'150','unit':'ед.','source_ref':'Новая цена поставщика'}]}
    url='/calculation-center/products/'+sku
    impact=client.post(url+'/cost-impact',json=body).json()
    assert impact['periods']==[]  # both source sales precede the change
    result=client.post(url+'/costs',json={**body,'impact_hash':impact['preview_hash']})
    assert result.status_code==201,result.text
    after=client.get('/v2/finance/overview',params=params).json()
    assert before['total']['cogs']==after['total']['cogs']
    assert before['total']['profit']==after['total']['profit']
    plan=compare(client,inputs(offers[0]))
    assert plan['items'][0]['totals']['unit_cost']=='7800.00'
    assert plan['items'][0]['now']['unit_cost']=='300.00'


def test_distribution_validation_unknown_general_and_permissions(client,economy):
    _, offers=economy
    body=inputs(offers[0]);body['general_expenses']=[]
    result=compare(client,body)
    assert result['pnl']['unallocated']['marketplace'] is None
    assert not result['pnl']['complete']
    body['items'][0]['distribution']=[{'day':'2026-10-01','units':30}]
    assert client.post(ROOT+'/compare',json=body).status_code==422
    body['items'][0]['distribution']=[{'day':'2026-11-01','units':31}]
    assert client.post(ROOT+'/compare',json=body).status_code==422
    saved,_=save(client,inputs(offers[0]))
    app.dependency_overrides[actor]=lambda:{'id':'other','roles':['head'],'tenant_id':'other','demo':False}
    assert client.get(ROOT+'/scenarios/'+saved['id']).status_code==404
    app.dependency_overrides.clear();login(client,'designer')
    assert client.get(ROOT,params={'month':'2026-10'}).status_code==403


def test_cost_impact_guard_and_closed_month_remains_frozen(client,economy):
    sku, offers=economy
    with Session(app.state.engine) as db:
        account=db.get(Offer,offers[0]).account_id
        raw=db.scalar(select(Fact).where(Fact.account_id==account,Fact.kind=='finance')).raw
        job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind='finance',since=date(2026,9,1),until=date(2026,9,30),status='done',next_attempt_at=now())
        db.add(job);db.flush()
        db.add(Fact(tenant_id='demo',account_id=account,kind='finance',source_id='closed-month-sale',external_sku='123',day=date(2026,9,10),category='sale',amount=None,quantity=1,raw=raw,payload_hash='c'*64,job_id=job.id))
        db.commit()
    # Establish a real closed revision through the existing close contract.
    monkey_month='2026-09'
    report=client.get('/pnl/'+monkey_month).json()
    from test_pnl import values
    saved=client.put('/pnl/'+monkey_month,json=values(report)).json()
    closed=client.post('/pnl/'+monkey_month+'/close',json={'version':saved['version'],'source_hash':saved['source_hash'],'reason':'Проверен месяц'})
    assert closed.status_code==200,closed.text
    before=client.get('/pnl/'+monkey_month).json()
    body={'expected_version':0,'effective_on':'2026-09-01','state':'confirmed','unit':'ед. каталога','source_ref':'Исправленный счёт',
        'request_key':str(uuid4()),'lines':[{'kind':'product','label':'Товар','quantity':'1','unit_price':'150','unit':'ед.','source_ref':'Исправленный счёт'}]}
    url='/calculation-center/products/'+sku
    preview=client.post(url+'/cost-impact',json=body)
    assert preview.status_code==200,preview.text
    periods={r['month']:r for r in preview.json()['periods']}
    assert periods['2026-10']['profit_delta']=='-150.00'  # 2 + 1 catalog units
    assert periods['2026-09']['profit_delta']=='-100.00' and periods['2026-09']['closed']
    assert client.post(url+'/costs',json={**body,'impact_hash':'b'*64}).status_code==409
    result=client.post(url+'/costs',json={**body,'impact_hash':preview.json()['preview_hash']})
    assert result.status_code==409,result.text
    after=client.get('/pnl/'+monkey_month).json()
    assert before['rows']==after['rows'] and before['totals']==after['totals']
