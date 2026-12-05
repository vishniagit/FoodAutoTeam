from tests.xlsx_golden import golden
"""P21: offline core commands, strict role/tenant boundaries and cent parity."""
from datetime import date
from decimal import Decimal
from io import BytesIO
import socket
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.main import app as full_app
from apps.api.models import Base, Audit, SKU
from apps.api.security import actor
from apps.api.domains.platform_v3.finance_advanced import router
from apps.api.services import cash_ledger, pnl, platform_finance_advanced as view
from apps.api.workspace_models import PurchaseOrder, Receipt, Supplier
from apps.api.opex_models import OpexEntry
from apps.api.calculation_models import ProductCostVersion

ROOT='/v3/finance/advanced'


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('P21 tests forbid outbound connections')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)


@pytest.fixture
def api(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'finance.db'),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    app=FastAPI();app.state.engine=engine
    app.state.user={'id':'owner','roles':['head'],'tenant_id':'p21','demo':False}
    def identity():
        if app.state.user is None:raise HTTPException(401,'Требуется вход')
        return app.state.user
    app.dependency_overrides[actor]=identity
    app.include_router(router,prefix='/v3')
    with Session(engine) as db:
        cash_ledger.seed(db,'p21')
        db.add(SKU(id='sku',tenant_id='p21',code='P21-1',name='Тестовый товар',category='Тест',cost=10,price=100,stock=5))
        db.add(Supplier(id='supplier',tenant_id='p21',name='Тестовый поставщик',country='Россия',language='ru',lead_days=1,moq=1,pack_size=1))
        db.add(PurchaseOrder(id='order',tenant_id='p21',sku_id='sku',supplier_id='supplier',quantity=5,unit_cost=Decimal('10.01'),expected_on=date(2026,10,10),status='received'))
        for i in (1,2):db.add(Receipt(id='receipt'+str(i),tenant_id='p21',order_id='order',received=2,defective=0,remaining=2,expires_on=date(2030,1,1),lot='Лот '+str(i),note=''))
        db.add(ProductCostVersion(id='cost',tenant_id='p21',sku_id='sku',version=1,effective_on=date(2026,1,1),state='confirmed',unit='шт',currency='RUB',unit_cost=Decimal('10.01'),snapshot={},lines=[],source_ref='Документ стоимости',request_key=str(uuid4()),request_hash='a'*64,created_by='owner'))
        db.commit()
    with TestClient(app) as client:yield client
    engine.dispose()


READS=[
 '/fees?month=2026-10&provider=wb','/fees?month=2026-10&provider=ozon','/wb?since=2026-10-01&until=2026-10-31',
 '/wb/operations?since=2026-10-01&until=2026-10-31','/payouts','/payout-events','/requests','/requests/options','/requests/payment-options',
 '/supplier-payments','/order-payments/plans','/order-payments/orders/order','/order-payments/calendar?start=2026-10-05',
 '/order-payments/cash-options','/lot-costs','/lot-costs/options','/lot-allocations','/lot-allocations/options',
 '/calculations','/calculations/imports','/calculations/rows','/calculations/products/sku/costs','/calculations/products/sku/records',
 '/calculations/products/sku/facts?channel=wb','/calculations/budget/records','/budget/2026-10','/budget/2026-10/history','/plan-fact/2026-10',
]


@pytest.mark.parametrize('path',READS)
def test_reads_normal_empty_and_role_boundary(api,path):
    response=api.get(ROOT+path)
    assert response.status_code==200,response.text
    assert response.headers['cache-control']=='no-store'
    if path.startswith('/fees'):
        assert response.json()['marketplace_costs'] is None
        assert response.json()['difference'] is None
    for role in ('marketplace_manager','designer'):
        api.app.state.user['roles']=[role]
        assert api.get(ROOT+path).status_code==403,path
    api.app.state.user=None
    assert api.get(ROOT+path).status_code==401


def request_body(**changes):
    return {'request_key':str(uuid4()),'title':'Тест P21 аренда','counterparty':'Тестовый поставщик','amount':'120.01','currency':'RUB',
            'pnl_code':'company_opex','allocations':[{'month':'2026-10','amount':'120.01'}],'payment_schedule':[],
            'source_note':'Акт за октябрь','documents':[],**changes}


def test_request_approval_payment_journal_idempotency_and_cas(api):
    body=request_body()
    result=api.post(ROOT+'/requests/for-order/order',json=body)
    assert result.status_code==201,result.text
    row=result.json();identity=row['id'];path=ROOT+'/requests/'+identity
    assert 'purchase_order:order' in row['documents']
    assert api.post(ROOT+'/requests/for-order/order',json=body).json()['unchanged']
    stale={**body,'version':0}
    assert api.patch(path,json=stale).status_code==422
    submitted=api.post(path+'/submit',json={'version':row['version'],'request_key':str(uuid4())})
    assert submitted.status_code==200,submitted.text
    row=submitted.json()
    approval=api.get(path+'/approval').json()
    # F3 separation of duties: the requester may not decide on their own request.
    own=api.post(path+'/decision',json={'version':approval['version'],'decision':'approve','comment':'Сам себе'})
    assert own.status_code==403 and 'Автор не может' in own.text
    requester=api.app.state.user
    api.app.state.user={**requester,'id':'second-head'}
    decision=api.post(path+'/decision',json={'version':approval['version'],'decision':'approve','comment':'Документ проверен'})
    assert decision.status_code==200,decision.text
    assert api.post(path+'/decision',json={'version':approval['version'],'decision':'approve'}).status_code==409
    api.app.state.user=requester
    row=api.get(path).json()
    confirmed=api.post(path+'/confirm',json={'version':row['version'],'reason':'Факт по акту','request_key':str(uuid4())})
    assert confirmed.status_code==200,confirmed.text
    row=confirmed.json()
    with Session(api.app.state.engine) as db:
        source=OpexEntry(id='cash',tenant_id='p21',day=date(2026,10,15),period=date(2026,10,1),amount=Decimal('120.01'),account='manual',direction='out',kind='opex',category='Аренда',category_code='rent',counterparty='Тестовый поставщик',created_by='owner')
        db.add(source);db.commit();cash_version=source.version
    payment={'version':row['version'],'request_key':str(uuid4()),'reason':'Платёж по банку','amount':'120.01','cash_entry_id':'cash','cash_version':cash_version}
    result=api.post(path+'/payments',json=payment)
    assert result.status_code==200,result.text
    assert result.json()['paid']=='120.01' and result.json()['remaining']=='0.00'
    assert api.post(path+'/payments',json=payment).json()['unchanged']
    assert api.get(path+'/history').json()['items']
    with Session(api.app.state.engine) as db:
        assert db.get(OpexEntry, 'cash').amount == Decimal('120.01')
        report=pnl.report(db,api.app.state.user,'2026-10')
        assert next(r for r in report['rows'] if r['code']=='company_opex')['auto']['amount']=='120.01'
        actions=list(db.scalars(select(Audit.action)))
        assert 'approval.decision' in actions and any('payment' in a for a in actions)
    api.app.state.user['tenant_id']='foreign'
    assert api.get(path).status_code==404
    assert api.get(path+'/approval').status_code==404


def test_payroll_request_and_approval_never_leak_without_grant(api):
    body=request_body(is_payroll=True,title='PRIVATE payroll')
    assert api.post(ROOT+'/requests',json=body).status_code==403
    api.app.state.user['roles']=['marketplace_manager']
    assert api.post(ROOT+'/requests',json=request_body()).status_code==403
    assert 'PRIVATE' not in api.get(ROOT+'/requests').text


def test_budget_plan_fact_exact_and_concurrent_save(api):
    saved=api.put(ROOT+'/budget/2026-10/plan',json={'budget_version':0,'lines':[{'code':'company_opex','amount':'123.45'}]})
    assert saved.status_code==200,saved.text
    assert api.put(ROOT+'/budget/2026-10/plan',json={'budget_version':0,'lines':[]}).status_code==409
    data=api.get(ROOT+'/plan-fact/2026-10').json()
    with Session(api.app.state.engine) as db:
        old=pnl.report(db,api.app.state.user,'2026-10')
        assert data['budget']==old['budget']
        assert [r['amount'] for r in data['rows']]==[r['amount'] for r in old['rows']]
    row=next(r for r in data['rows'] if r['code']=='company_opex')
    assert row['plan']=='123.45'
    assert row['plan_difference'] is None
    assert api.post(ROOT+'/budget/2026-10/approve',json={'budget_version':1,'reason':'План согласован'}).status_code==200


def test_lot_costs_allocation_preserve_stock_and_p14_versions(api):
    payload={'receipt_id':'receipt1','receipt_version':1,'order_version':1,'currency':'RUB','effective_on':'2026-10-01','base_cost_source':'Счёт поставщика','charges':[{'kind':'freight','amount':'0.03','source_ref':'Накладная'}]}
    result=api.post(ROOT+'/lot-costs',json=payload)
    assert result.status_code==201,result.text
    row=result.json();assert row['total_cost']=='20.05'
    assert api.post(ROOT+'/lot-costs/'+row['id']+'/finalize',json={'version':1,'receipt_version':1,'order_version':1}).status_code==200
    assert len(api.get(ROOT+'/lot-costs/'+row['id']+'/history').json())==2
    body={'receipts':[{'receipt_id':'receipt'+str(i),'receipt_version':1,'order_version':1} for i in (1,2)],'charges':[{'charge_id':'freight','kind':'freight','method':'quantity','amount':'0.03','source_ref':'Накладная'}],'effective_on':'2026-10-01','base_cost_source':'Счёт поставщика'}
    preview=api.post(ROOT+'/lot-allocations/preview',json=body)
    assert preview.status_code==200,preview.text
    persist={**body,'preview_hash':preview.json()['preview_hash'],'idempotency_key':str(uuid4())}
    result=api.post(ROOT+'/lot-allocations',json=persist)
    assert result.status_code==200,result.text
    assert api.post(ROOT+'/lot-allocations',json=persist).json()['unchanged']
    assert result.json()['result']['totals']['additional_cost']=='0.03'
    with Session(api.app.state.engine) as db:
        assert db.get(SKU,'sku').stock==5 and db.get(SKU,'sku').cost==10
        assert len(list(db.scalars(select(ProductCostVersion))))==1
    assert api.post(ROOT+'/calculations/products/sku/costs',json={}).status_code==405


def economics():
    return {'channel':'wb','as_of':'2026-10-01','price':'100','fees_pct':'10','ads_pct':'5','target_margin_pct':'20','logistics':'1','fulfillment':'2','other_per_unit':'0','units':10,'overhead':'3','source_ref':'Тестовые ставки'}


@pytest.mark.parametrize('kind,inputs',[
 ('economics',economics()),
 ('launch',{'as_of':'2026-10-01','batch_units':100,'moq':10,'monthly_units':20,'contribution_per_unit':'15.01','setup_cost':'10','freight':'20','working_capital':'30','source_ref':'Тест запуска'}),
 ('procurement',{'as_of':'2026-10-01','channel':'all','daily_demand':'2','available':10,'reserved':0,'lead_days':5,'safety_days':3,'shelf_life_days':365,'moq':10,'pack_units':1,'budget':'1000','source_ref':'Тест закупки','stock_basis':'global_shared_stock'}),
])
def test_calculations_save_preview_hash_replay_and_no_posting(api,kind,inputs):
    path=ROOT+'/calculations/products/sku'
    preview=api.post(path+'/preview',json={'kind':kind,'inputs':inputs})
    assert preview.status_code==200,preview.text
    body={'kind':kind,'inputs':inputs,'preview_hash':preview.json()['preview_hash'],'request_key':str(uuid4())}
    result=api.post(path+'/records',json=body)
    assert result.status_code==201,result.text
    assert api.post(path+'/records',json=body).json()['unchanged']
    assert api.post(path+'/records',json={**body,'preview_hash':'0'*64,'request_key':str(uuid4())}).status_code==409
    assert len(api.get(path+'/records').json()['items'])==1
    api.app.state.user['tenant_id']='foreign'
    assert api.get(path+'/records').status_code==404


def test_fee_exact_cents_shared_charges_and_export_match_screen(api,monkeypatch):
    from apps.api.services import money_v2
    original=money_v2.finance
    def fixture(db,user,since,until,**kwargs):
        if kwargs.get('provider'):
            return {'providers':[{'account_id':'wb','complete':True,'estimate':False,'unknown':[], 'lines':[{'key':'commission','amount':'-10.01'},{'key':'ads','amount':'-2.03'},{'key':'compensation','amount':'1.02'}]}],
                    'products':[{'id':'sku','code':'P21-1','name':'=SUM(A1)','expense_groups':{'commission':'10.01','ads':'2.03'}},{'id':None,'code':'','name':'Общие','shared':True,'expense_groups':{'storage':'0.02'}}]}
        return original(db,user,since,until,**kwargs)
    monkeypatch.setattr(money_v2,'finance',fixture)
    # The P&L facade retains the authoritative result even when it differs.
    monkeypatch.setattr(view.pnl,'report',lambda *args:{'rows':[{'code':'marketplace_costs','amount':'10.01','auto':{'amount':'10.01'}}], 'channels':{'rows':[{'code':'marketplace_costs','values':{'wb':'10.01'}}]}})
    response=api.get(ROOT+'/fees?month=2026-10')
    assert response.status_code==200,response.text
    data=response.json();assert data['marketplace_costs']=='10.01' and data['difference']=='0.00'
    assert data['total']=='12.06'
    filtered=api.get(ROOT+'/fees?month=2026-10&q=P21-1&category=commission').json()
    assert filtered['total']=='10.01'
    exported=api.post(ROOT+'/export',json={'month':'2026-10','provider':'wb','kind':'fees','q':'P21-1','category':'commission'})
    assert exported.status_code==200,exported.text
    from openpyxl import load_workbook
    book=golden(exported, api.app.state.engine, 'platform.finance.advanced.exported')
    assert book.sheetnames==['Финансы','Итоги','Условия выгрузки']
    assert book['Финансы']['D2'].value==10.01
    assert book['Финансы']['B2'].data_type=='s'
    assert '₽' in book['Финансы']['D2'].number_format
    assert dict(book['Условия выгрузки'].values)['Период с'].date()==date(2026,10,1)
    assert dict(book['Условия выгрузки'].values)['Автор'] == 'Имя автора не указано'


def test_payout_received_reconciled_event_audit_and_readback(api,monkeypatch):
    from apps.api.services import payouts_v2,payout_register_v2
    monkeypatch.setattr(payouts_v2,'overview',lambda *args:{'items':[{'provider':'wb','since':'2026-10-05','until':'2026-10-11','closed':True,'amount':'100.01','complete':True,'without':[]}]})
    monkeypatch.setattr(payout_register_v2,'moscow_today',lambda:date(2026,10,19))
    waiting = api.get(ROOT+'/payouts').json()
    assert waiting['items'][0]['state'] == 'waiting'
    assert waiting['items'][0]['difference'] is None
    assert Decimal(waiting['summary']['expected_open']) == Decimal('100.01')
    body={'amount':'100.01','received_on':'2026-10-12','bank_account':'Расчётный счёт','document':'Поручение P21','note':'Документ банка проверен','decision':'accept','idempotency_key':str(uuid4())}
    result=api.post(ROOT+'/payouts/wb/2026-10-05/received',json=body)
    assert result.status_code==200,result.text
    assert result.json()['state']=='matched'
    assert result.json()['external_writes']==0
    row=api.get(ROOT+'/payouts').json()['items'][0]
    assert row['state']=='matched' and Decimal(row['difference'])==0
    events=api.get(ROOT+'/payout-events').json()['items']
    assert len(events)==1
    detail=api.get(ROOT+'/payout-events/'+events[0]['id']).json()
    assert detail['integrity']=='verified'
    with Session(api.app.state.engine) as db:
        assert 'finance.payout_reconciled' in db.scalars(select(Audit.action)).all()


def test_payout_discrepancy_does_not_inflate_expected_cash(api, monkeypatch):
    from apps.api.services import payouts_v2, payout_register_v2
    monkeypatch.setattr(payouts_v2, 'overview', lambda *args: {'items': [
        {'provider': 'wb', 'since': '2026-10-05', 'until': '2026-10-11',
         'closed': True, 'amount': '500.00', 'complete': True, 'without': []},
        {'provider': 'ozon', 'since': '2026-10-01', 'until': '2026-10-15',
         'closed': True, 'amount': '200.00', 'complete': True, 'without': []},
    ]})
    monkeypatch.setattr(payout_register_v2, 'moscow_today', lambda: date(2026, 10, 23))
    result = api.post(ROOT+'/payouts/wb/2026-10-05/received', json={
        'amount': '375.00', 'received_on': '2026-10-12', 'bank_account': 'Расчётный счёт',
        'document': 'Выписка № 16', 'note': 'Нужна сверка', 'decision': 'mismatch',
        'idempotency_key': str(uuid4()),
    })
    assert result.status_code == 200, result.text
    data = api.get(ROOT+'/payouts').json()
    received, waiting = data['items']
    assert received['state'] == 'mismatch' and Decimal(received['difference']) == Decimal('-125.00')
    assert waiting['difference'] is None and waiting['state'] == 'waiting'
    assert Decimal(data['summary']['expected_open']) == Decimal('200.00')


def test_supplier_order_terms_confirm_payment_and_history(api):
    path=ROOT+'/order-payments/orders/order'
    base={'version':0,'order_version':1,'source_ref':'Договор поставки P21','source_note':'Ручной график после согласования','idempotency_key':str(uuid4())}
    terms=api.put(path+'/terms',json={**base,'stages':[{'stage_id':'full','label':'Полная оплата','due_on':'2026-10-15','amount':'50.05'}]})
    assert terms.status_code==200,terms.text
    data=api.get(path).json();plan=data['plan']
    base.update(version=plan['version'],idempotency_key=str(uuid4()))
    confirm=api.post(path+'/confirm',json=base)
    assert confirm.status_code==200,confirm.text
    data=api.get(path).json();plan=data['plan']
    base.update(version=plan['version'],idempotency_key=str(uuid4()))
    result=api.post(path+'/payments',json={**base,'stage_id':'full','amount':'50.05','paid_on':'2026-10-15'})
    assert result.status_code==200,result.text
    assert api.get(path).json()['plan']['paid']=='50.05'
    assert len(api.get(ROOT+'/order-payments/plans/'+plan['id']+'/history').json()['items'])==3
    with Session(api.app.state.engine) as db:
        assert db.get(PurchaseOrder,'order').version==1


def test_calculation_sources_import_resolution_and_cost_privacy(api):
    body={'name':'P21 документ','source_ref':'Документ команды','metadata':{},'rows':[{'kind':'procurement','sheet':'Закупка','source_line':1,'code':'P21-1','name':'Тестовый товар','raw':{},'issues':[]}]}
    assert api.post(ROOT+'/calculations/imports/preview',json=body).status_code==200
    saved=api.post(ROOT+'/calculations/imports',json=body)
    assert saved.status_code==201,saved.text
    row=api.get(ROOT+'/calculations/rows').json()['items'][0]
    assert api.get(ROOT+'/calculations/rows/'+row['id']+'/comparison?sku_id=sku').status_code==200
    decision={'version':1,'action':'link','sku_id':'sku','note':'Код и состав проверены'}
    assert api.post(ROOT+'/calculations/rows/'+row['id']+'/resolve',json=decision).status_code==200
    assert api.post(ROOT+'/calculations/rows/'+row['id']+'/resolve',json=decision).status_code==409
    assert api.get(ROOT+'/calculations/rows/'+row['id']).json()['status']=='linked'
    api.app.state.user['tenant_id']='foreign'
    assert api.get(ROOT+'/calculations/rows/'+row['id']).status_code==404


def test_all_facade_mutations_require_identity_and_reject_bad_input(api):
    paths=[]
    for route in router.routes:
        for method in route.methods:
            if method in {'POST','PUT','PATCH'}:
                path=route.path.replace('{identity}','missing').replace('{sku_id}','sku').replace('{month}','2026-10').replace('{order_id}','order').replace('{provider}','wb').replace('{since}','2026-10-05').replace('{allocation_id}','missing')
                paths.append((method,'/v3'+path))
    for method,path in paths:
        api.app.state.user['roles']=['designer']
        result=api.request(method,path,json={})
        assert result.status_code in (403,422),(method,path,result.text)
    api.app.state.user=None
    for method,path in paths:
        assert api.request(method,path,json={}).status_code==401,(method,path)


def test_audit_failure_rolls_back_supplier_plan_and_evidence(api,monkeypatch):
    from apps.api.domains.platform_v3 import finance_advanced as domain
    from apps.api.order_payment_models import OrderPaymentPlan,OrderPaymentEvidence
    def fail(*args,**kwargs):raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(domain,'log',fail)
    body={'version':0,'order_version':1,'source_ref':'Договор P21','source_note':'Проверка атомарности','idempotency_key':str(uuid4()),'stages':[{'stage_id':'full','label':'Полная оплата','due_on':'2026-10-15','amount':'50.05'}]}
    with pytest.raises(RuntimeError,match='synthetic audit failure'):
        api.put(ROOT+'/order-payments/orders/order/terms',json=body)
    with Session(api.app.state.engine) as db:
        assert not list(db.scalars(select(OrderPaymentPlan)))
        assert not list(db.scalars(select(OrderPaymentEvidence)))


def test_fee_cache_ignores_unrelated_events_and_invalidates_finance_changes(api,monkeypatch):
    from apps.api.services import platform_ops_cache
    platform_ops_cache.clear();calls=[]
    def projection(*args,**kwargs):
        calls.append(1)
        return {'items':[],'lines':[],'total':None,'month':'2026-10'}
    monkeypatch.setattr(view,'fees',projection)
    path=ROOT+'/fees?month=2026-10'
    assert api.get(path).status_code==200
    with Session(api.app.state.engine) as db:
        db.add(Audit(tenant_id='p21',actor='owner',action='platform.prefs.updated',detail={}))
        db.commit()
    assert api.get(path).status_code==200
    assert len(calls)==1
    with Session(api.app.state.engine) as db:
        db.add(Audit(tenant_id='p21',actor='owner',action='pnl.form_saved',detail={}))
        db.commit()
    assert api.get(path).status_code==200
    assert len(calls)==2
    api.app.state.user['tenant_id']='foreign'
    assert api.get(path).status_code==200
    assert len(calls)==3


@pytest.mark.parametrize('kind', ['fees', 'products', 'reports', 'operations'])
@pytest.mark.parametrize('empty', [False, True])
def test_all_advanced_exports_golden_and_roles(api, monkeypatch, kind, empty):
    from apps.api.services import wb_finance_v2
    row = {'code': '=SKU', 'name': '-10% скидка', 'day': '2026-10-01', 'id': 'operation',
           'account': 'WB', 'revenue': '1367416.32', 'payout': '1234567.89', 'components': {}}
    monkeypatch.setattr(wb_finance_v2, 'report_data', lambda *a, **kw: (
        {'since': '2026-10-01', 'until': '2026-10-31', 'ready': True, 'quality': [],
         'products': [] if empty else [row], 'reports': [] if empty else [{**row, 'total': row}],
         'lines': [] if empty else [{'label': '=Статья', 'amount': '1367416.32'}]}, [] if empty else [row]))
    if kind == 'fees':
        monkeypatch.setattr(view, 'fees', lambda *a, **kw: {
            'items': [] if empty else [{**row, 'label': '=Удержание', 'amount': '1367416.32'}],
            'lines': [], 'complete': True, 'reason': None})
    body = {'month': '2026-10', 'provider': 'wb', 'kind': kind}
    book = golden(api.post(ROOT+'/export', json=body), api.app.state.engine, 'platform.finance.advanced.exported')
    if not empty:
        ws = book['Финансы']
        amount = ws['D2'] if kind == 'fees' else ws['E2']
        assert amount.value == 1367416.32 and amount.number_format == view.MONEY_FORMAT
    for role in ('marketplace_manager', 'designer'):
        api.app.state.user['roles'] = [role]
        assert api.post(ROOT+'/export', json=body).status_code == 403
    api.app.state.user = None
    assert api.post(ROOT+'/export', json=body).status_code == 401
