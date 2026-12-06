"""F2 regressions: period integrity, receipts, cash flow and exact accruals. Offline."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select, func, event
from sqlalchemy.orm import Session

from test_platform_finance_input import client, offline, expense, cost_payload, grant, statement, cost_file
from test_platform_finance_advanced import request_body
from apps.api.domains.platform_v3 import finance_advanced
from apps.api.models import Audit, now
from apps.api.pnl_models import PnlMonth, PnlRevision
from apps.api.opex_models import OpexEntry, CashCategory, CashAccount, CashImport
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob
from apps.api.services import pnl, cash_ledger, platform_finance_advanced, business_accrual, payouts_v2, platform_ops_cache
from apps.api.services.lot_costs import calculate

ROOT = '/v3/finance/advanced'


@pytest.fixture
def api(client):
    client.app.include_router(finance_advanced.router, prefix='/v3')
    platform_ops_cache.clear()
    return client


def closed(api, month='2026-11'):
    with Session(api.app.state.engine) as db:
        report=pnl.report(db,api.app.state.user,month)
        book=PnlMonth(tenant_id='p14',month=date.fromisoformat(month+'-01'),status='closed',settings=report['settings'],closed_snapshot=report,version=1)
        db.add(book);db.flush()
        db.add(PnlRevision(tenant_id='p14',month_id=book.id,version=1,action='close',reason='Закрытие для теста',snapshot=report,fingerprint=pnl.digest(report),created_by='owner'))
        db.commit()
    return report


@pytest.mark.parametrize('operation', ['create','edit','move','delete','bulk','import','plan','cost','cost_file','request'])
def test_closed_month_rejects_every_write_atomically(api, operation):
    row=api.post('/v3/expenses',json=expense()).json()
    preview=api.post('/v3/finance/imports/preview',json=statement()).json()
    file=cost_file([['P14-SKU',31.25]])
    cp=api.post('/v3/finance/cost-import/preview',json=file).json()
    closed(api)
    calls={
        'create':('post','/v3/expenses',expense()),
        'edit':('patch','/v3/expenses/'+row['id'],{'version':1,'amount':'99.00'}),
        'move':('patch','/v3/expenses/'+row['id'],{'version':1,'period':'2026-10-01','paid_on':'2026-10-20'}),
        'delete':('delete','/v3/expenses/'+row['id']+'?confirm=true&version=1',None),
        'bulk':('post','/v3/expenses/bulk-category',{'items':[{'id':row['id'],'version':1}],'category_code':'services'}),
        'import':('post','/v3/finance/imports/'+preview['id']+'/apply',{'version':preview['version']}),
        'plan':('put','/v3/finance/plans/'+str(uuid4()),{'version':0,'month':'2026-11','category_code':'rent','amount':'5.00'}),
        'cost':('post','/v3/costs/sku/versions',cost_payload(effective_on='2026-10-01')),
        'cost_file':('post','/v3/finance/cost-import/apply',{**file,'preview_hash':cp['preview_hash'],'request_key':str(uuid4()),'effective_on':'2026-10-01','note':'Файл себестоимости'}),
        'request':('post',ROOT+'/requests',request_body(allocations=[{'month':'2026-11','amount':'120.01'}])),
    }
    method,path,body=calls[operation]
    result=api.request(method,path,json=body)
    assert result.status_code==409,result.text
    assert 'закрыт' in result.json()['detail']
    with Session(api.app.state.engine) as db:
        original=db.get(OpexEntry,row['id'])
        assert original.version==1 and original.amount==Decimal('123.45') and original.deleted_at is None
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='pnl.reopen'))==0
        assert not db.get(CashImport,preview['id']).applied


def test_reopen_requires_head_reason_and_cas_and_writes_audit(api):
    frozen=closed(api)
    body={'version':1,'source_hash':frozen['source_hash'],'reason':'Исправление исходного документа'}
    assert api.post('/v3/pnl/2026-11/reopen',json={**body,'reason':'  '}).status_code==422
    api.app.state.user['roles']=['admin']
    assert api.post('/v3/pnl/2026-11/reopen',json=body).status_code==403
    api.app.state.user['roles']=['head']
    assert api.post('/v3/pnl/2026-11/reopen',json={**body,'version':2}).status_code==409
    result=api.post('/v3/pnl/2026-11/reopen',json=body)
    assert result.status_code==200,result.text
    assert result.json()['status']=='draft'
    assert api.post('/v3/expenses',json=expense()).status_code==201
    with Session(api.app.state.engine) as db:
        audit=db.scalar(select(Audit).where(Audit.action=='pnl.reopen'))
        assert audit.detail['reason']==body['reason']


def test_refund_reduces_same_article_and_explicit_inflow_mapping(api):
    assert api.post('/v3/expenses',json=expense(amount='100.00')).status_code==201
    assert api.post('/v3/expenses',json=expense(amount='15.01',direction='in')).status_code==201
    with Session(api.app.state.engine) as db:
        db.add(CashCategory(tenant_id='p14',code='b2b',name='Оптовая выручка',kind='other_income',direction='in',pnl_code='sales'))
        db.add(CashCategory(tenant_id='p14',code='b2b_cogs',name='Себестоимость опта',kind='cogs_payment',direction='out',pnl_code='cogs'))
        db.commit()
    assert api.post('/v3/expenses',json=expense(amount='1000.01',direction='in',kind='other_income',category_code='b2b')).status_code==201
    assert api.post('/v3/expenses',json=expense(amount='400.02',kind='cogs_payment',category_code='b2b_cogs')).status_code==201
    with Session(api.app.state.engine) as db:
        result=business_accrual.projection(db,'p14',date(2026,11,1),date(2026,11,30))
        assert result['by_pnl']['company_opex']==Decimal('97.33') # includes legacy 12.34
        assert result['by_pnl']['sales']==Decimal('1000.01')
        assert result['by_pnl']['cogs']==Decimal('400.02')
    report=api.get('/v3/pnl?months=2026-11&fresh=true').json()['months'][0]
    assert next(r['amount'] for r in report['rows'] if r['code']=='sales')=='1000.01'
    assert next(r['amount'] for r in report['rows'] if r['code']=='cogs')=='400.02'
    assert all(r['direction']=='out' for r in api.get('/v3/expenses?period=2026-11').json()['items'])
    assert len(api.get('/v3/expenses?period=2026-11&direction=in').json()['items'])==2


def test_cashflow_inflows_transfers_balances_forecast(api):
    with Session(api.app.state.engine) as db:
        account=db.scalar(select(CashAccount).where(CashAccount.code=='manual'))
        account.opening_balance=Decimal('1000');account.opening_verified=True
        db.add_all([OpexEntry(tenant_id='p14',day=date(2026,11,2),period=date(2026,11,1),amount=Decimal(amount),direction=direction,
                   kind=kind,account='manual',category='Тест',category_code='transfer' if kind=='transfer' else 'rent',created_by='owner')
                    for amount,direction,kind in [('500','in','other_income'),('200','out','transfer'),('200','in','transfer')]])
        db.commit()
    result=api.get('/v3/finance/calendar?months=2026-11').json()['cashflow'][0]
    assert result['opening']=='1000.00' and result['closing']=='1487.66'
    assert result['months'][0]['income']=='500.00' and result['months'][0]['payments']=='12.34'
    assert result['months'][0]['transfers']=='0.00' and result['forecast']['funding_gap']=='0.00'


def test_payouts_and_cash_forecast_share_bank_state_and_dates(api, monkeypatch):
    from apps.api.services import payouts_v2, payout_register_v2, calc_settings
    today = date(2026, 12, 5)
    monkeypatch.setattr(payout_register_v2, 'moscow_today', lambda: today)
    wb = dict(provider='wb', since='2026-11-23', until='2026-11-29', account_id='wb-main',
              closed=True, amount='100.01', complete=True, without=[])
    ozon = dict(wb, provider='ozon', since='2026-11-16', until='2026-11-30', account_id='ozon-main', amount='200.02')
    overdue = dict(wb, since='2026-11-02', until='2026-11-08', amount='300.03')
    grace = dict(wb, since='2026-11-16', until='2026-11-22', amount='400.04')
    monkeypatch.setattr(payouts_v2, 'overview', lambda *args: {'items': [wb, ozon, overdue, grace]})
    tenant = 'p14'
    with Session(api.app.state.engine) as db:
        db.add_all([
            MarketplaceAccount(id='ym-main', tenant_id=tenant, provider='ym', account_key='main',
                               label='Кабинет Маркета', secret_ref='fixture'),
            MarketplaceFact(id='ym-order', tenant_id=tenant, account_id='ym-main', kind='payments',
                            source_id='fixture', external_sku='1', day=today, category='payments',
                            amount=Decimal('500.05'), quantity=0, raw={
                                'bankOrderId': 'PU-1', 'bankOrderDate': '2026-12-05', 'bankSum': '500.05',
                            }, payload_hash='1'*64, job_id='fixture'),
        ])
        db.commit()
    empty_bank = api.get('/v3/finance/payouts').json()
    assert empty_bank == api.get(ROOT+'/payouts').json()
    assert empty_bank['bank_data_missing'] is True
    assert any(row['provider'] == 'ym' for row in empty_bank['items'])

    with Session(api.app.state.engine) as db:
        db.add(CashAccount(tenant_id=tenant, code='settlement', name='Основной счёт',
                           opening_on=date(2026, 1, 1), opening_balance=Decimal('1000')))
        db.add(OpexEntry(tenant_id=tenant, day=today+timedelta(days=3), period=today.replace(day=1),
                         amount=Decimal('20.00'), direction='out', kind='opex', account='settlement',
                         category='Учебный платёж', created_by='head', planned=True))
        db.commit()
    cfg_get = calc_settings.get
    options = {
        ('channels.payout_delay_days', 'wb'): 7,
        ('channels.payout_delay_days', 'ozon'): 9,
        ('channels.payout_cash_accounts', None): '{"wb-main":"settlement"}',
    }
    monkeypatch.setattr(calc_settings, 'get', lambda db, tenant, key, provider=None:
                        options[(key, provider)] if (key, provider) in options else cfg_get(db, tenant, key, provider))
    register = api.get('/v3/finance/payouts').json()
    assert register == api.get(ROOT+'/payouts').json()
    assert register['bank_data_missing'] is True  # A ledger account alone has no applied statement.
    assert register['summary'] == {
        'waiting': 4, 'expected_open': '1200.12', 'mismatch': 0, 'unreconciled': 1,
        'unreconciled_amount': '300.03', 'unreconciled_since': '2026-11-15',
    }
    assert next(row for row in register['items'] if row['amount']=='300.03')['difference'] is None
    data = api.get('/v3/finance/calendar?months=2026-12').json()
    assert data['forecast']['marketplace_total'] == '800.08'
    assert data['forecast']['net'] == '780.08'
    assert [(row['day'], row['account'], row['amount']) for row in data['forecast']['payouts']] == [
        ('2026-12-05', None, '500.05'), ('2026-12-06', 'settlement', '100.01'),
        ('2026-12-09', None, '200.02'),
    ]
    account = next(row for row in data['cashflow'] if row['code'] == 'settlement')
    assert account['forecast']['closing_cash'] == '1080.01'
    assert account['closing'] == '1000.00'
    assert api.get('/v3/finance/calendar?months=2026-01').json()['forecast']['payouts'] == []


def seed_payout(api, amount='1000.01', day=date(2026,5,4)):
    with Session(api.app.state.engine) as db:
        account=MarketplaceAccount(tenant_id='p14',provider='wb',account_key='fixture',label='WB тест',secret_ref='fixture')
        db.add(account);db.flush()
        db.add(MarketplaceFact(tenant_id='p14',account_id=account.id,kind='sales',source_id='fixture',external_sku='1',day=day,
            category='sale',amount=Decimal(amount),quantity=1,raw={'forPay':amount},payload_hash='f'*64,job_id='fixture'))
        db.commit()
    return payouts_v2.period_of('wb',day)


def test_old_open_period_and_one_click_matching_idempotency(api):
    since,until=seed_payout(api)
    row=api.post('/v3/expenses',json=expense(paid_on='2026-05-12',period='2026-05-01',amount='1000.01',kind='marketplace_income',category_code='mp_income',direction='in',counterparty='РВБ')).json()
    # Category code comes from the existing dictionary.
    if 'id' not in row:
        with Session(api.app.state.engine) as db:
            code=db.scalar(select(CashCategory.code).where(CashCategory.tenant_id=='p14',CashCategory.kind=='marketplace_income'))
        row=api.post('/v3/expenses',json=expense(paid_on='2026-05-12',period='2026-05-01',amount='1000.01',kind='marketplace_income',category_code=code,direction='in',counterparty='РВБ')).json()
    data=api.get(ROOT+'/payouts').json()
    assert data['items'][0]['since']==str(since)
    assert data['items'][0]['suggestions'][0]['id']==row['id']
    body={'operation_id':row['id'],'operation_version':row['version'],'request_key':str(uuid4())}
    path=ROOT+f'/payouts/wb/{since}/match'
    result=api.post(path,json=body)
    assert result.status_code==200,result.text
    assert result.json()['state']=='matched'
    assert api.post(path,json=body).json()['unchanged']
    assert api.get(ROOT+'/payouts').json()['items'][0]['suggestions']==[]
    with Session(api.app.state.engine) as db:
        assert db.get(OpexEntry,row['id']).links['receipt_id']


def test_partial_receipts_do_not_close_period_and_large_acceptance_needs_head_reason(api):
    since,until=seed_payout(api)
    path=ROOT+f'/payouts/wb/{since}/received'
    body={'amount':'600.00','received_on':'2026-05-12','bank_account':'manual','document':'п/п 1','idempotency_key':str(uuid4())}
    assert api.post(path,json={**body,'decision':'accept'}).status_code==409
    response=api.post(path,json=body)
    assert response.status_code==200,response.text
    assert response.json()['state']=='mismatch'
    result=api.post(path,json={**body,'amount':'400.01','document':'п/п 2','idempotency_key':str(uuid4())})
    assert result.status_code==200,result.text
    assert result.json()['state']=='matched'


def test_excluded_advertising_and_hidden_count_do_not_leak_payroll(api):
    grant(api)
    assert api.post('/v3/expenses',json=expense(amount='134532.43',category_code='ads')).status_code==201
    with Session(api.app.state.engine) as db:
        db.add(OpexEntry(tenant_id='p14',day=date(2026,11,2),amount=Decimal('354200'),kind='unclassified',category='Без статьи',review=True,
                         source_key='private-bank',source={'document':'private'},note='PRIVATE NAME',created_by='owner'))
        db.commit()
    api.app.state.user['id']='without-payroll'
    report=api.get('/v3/pnl?months=2026-11&fresh=true').json()['months'][0]
    assert next(x for x in report['excluded'] if x['code']=='advertising')['amount']=='134532.43'
    assert report['hidden_unresolved_count']==1
    journal=api.get('/v3/expenses?period=2026-11').json()
    assert journal['hidden_count']==1 and 'PRIVATE NAME' not in str(journal)


def test_good_units_exact_allocation_and_zero_good_units():
    calc=calculate({'received':3,'defective':1,'unit_purchase_cost':'10.00'},[{'amount':'0.01'}])
    assert calc['total_cost']=='30.01' and calc['quantity']==2 and calc['unit_cost_rounded']=='15.01'
    allocation=calc['allocation']
    assert Decimal(allocation['unit_cost_floor'])*allocation['units_at_floor']+Decimal(allocation['unit_cost_plus_cent'])*allocation['units_at_plus_cent']==Decimal('30.01')
    with pytest.raises(Exception):calculate({'received':3,'defective':3,'unit_purchase_cost':'10.00'},[])


@pytest.mark.parametrize('role',['marketplace_manager','designer'])
@pytest.mark.parametrize('path',['/supplier-aging','/plan-fact/2026-10?mode=quarter','/plan-fact/2026-10?mode=ytd'])
def test_new_reads_preserve_permissions(api,role,path):
    api.app.state.user['roles']=[role]
    assert api.get(ROOT+path).status_code==403


def test_empty_new_reads_and_plan_totals(api):
    assert api.get(ROOT+'/supplier-aging').json()['buckets']['unknown']=='0.00'
    monthly=api.get(ROOT+'/plan-fact/2026-10').json()
    assert 'plan_difference' in monthly['totals'][0] and monthly['tax_suggestion']['amount'] is None
    for mode,count in [('quarter',3),('ytd',10)]:
        result=api.get(ROOT+'/plan-fact/2026-10?mode='+mode)
        assert result.status_code==200,result.text
        assert len(result.json()['months'])==count


def test_category_creation_carries_income_and_cogs_to_pnl(api):
    for code,kind,direction,pnl_code in [('new_wholesale','other_income','in','sales'),('new_cogs','cogs_payment','out','cogs')]:
        result=api.post('/v3/finance/categories',json={'code':code,'name':'Новая статья','kind':kind,'direction':direction,'pnl_code':pnl_code})
        assert result.status_code==201,result.text
        assert result.json()['pnl_code']==pnl_code
    assert api.post('/v3/finance/categories',json={'code':'bad','name':'Ошибка','kind':'transfer','direction':'both','pnl_code':'sales'}).status_code==422
    api.app.state.user['roles']=['marketplace_manager']
    assert api.post('/v3/finance/categories',json={'code':'forbidden','name':'Статья','kind':'other_income','direction':'in','pnl_code':'sales'}).status_code==403


from test_platform_finance_advanced import api as advanced_api


def test_finalized_lot_can_publish_cost_version_with_source_and_retry(advanced_api):
    from apps.api.workspace_models import Receipt
    from apps.api.calculation_models import ProductCostVersion
    with Session(advanced_api.app.state.engine) as db:
        db.get(Receipt,'receipt1').defective=1
        db.commit()
    result=advanced_api.post(ROOT+'/lot-costs',json={'receipt_id':'receipt1','receipt_version':1,'order_version':1,
        'effective_on':'2026-10-01','base_cost_source':'Накладная','charges':[]})
    assert result.status_code==201,result.text
    row=result.json()
    assert row['unit_cost']=='20.02'
    result=advanced_api.post(ROOT+'/lot-costs/'+row['id']+'/finalize',json={'version':1,'receipt_version':1,'order_version':1})
    assert result.status_code==200,result.text
    body={'version':2,'expected_version':1,'request_key':str(uuid4())}
    result=advanced_api.post(ROOT+'/lot-costs/'+row['id']+'/apply',json=body)
    assert result.status_code==200,result.text
    assert Decimal(result.json()['unit_cost'])==Decimal('20.02')
    assert advanced_api.post(ROOT+'/lot-costs/'+row['id']+'/apply',json=body).json()['unchanged']
    with Session(advanced_api.app.state.engine) as db:
        row=db.scalar(select(ProductCostVersion).where(ProductCostVersion.version==2))
        assert row.snapshot['lot_cost_id'] and row.source_ref.startswith('Партия')


def test_tax_helper_only_uses_explicit_rates_and_confirmed_basis():
    report={'settings':{'tax_regime':'УСН доходы','tax_rate':'6','vat_status':'payer','vat_rate':'5','tax_effective_from':'2026-01-01'},
            'since':'2026-10-01','totals':[{'key':'net_revenue','label':'Выручка','amount':'1000.01'}, {'key':'before_tax','label':'Прибыль','amount':'200.00'}]}
    result=platform_finance_advanced.tax_suggestion(report)
    assert result['amount']=='60.00' and result['vat_amount']=='47.62' and result['requires_confirmation']
    report['settings']['tax_regime']='УСН доходы минус расходы'
    assert platform_finance_advanced.tax_suggestion(report)['amount']=='12.00'
    report['settings']['tax_rate']=None
    assert platform_finance_advanced.tax_suggestion(report)['amount'] is None
    report['settings']['tax_effective_from']='2026-11-01'
    assert platform_finance_advanced.tax_suggestion(report)['vat_amount'] is None


@pytest.mark.parametrize('action',['edit','submit','confirm','cancel','payments','unallocate'])
def test_existing_request_cannot_change_closed_allocations(api,action):
    body=request_body(allocations=[{'month':'2026-11','amount':'120.01'}])
    response=api.post(ROOT+'/requests',json=body)
    assert response.status_code==201,response.text
    row=response.json();closed(api)
    path=ROOT+'/requests/'+row['id']
    payload={'version':row['version'],'request_key':str(uuid4())}
    method='post'
    if action=='edit':method='patch';payload={**body,**payload}
    else:
        path+='/payments/missing/unallocate' if action=='unallocate' else '/'+action
        if action!='submit':payload['reason']='Корректировка расхода'
        if action=='payments':payload.update(cash_entry_id='legacy',cash_version=1,amount='10.00')
    result=api.request(method,path,json=payload)
    assert result.status_code==409,result.text
    assert 'закрыт' in result.json()['detail']


def test_import_can_carry_unchanged_receipts_of_a_closed_month(api):
    with Session(api.app.state.engine) as db:
        db.add(OpexEntry(tenant_id='p14',day=date(2026,11,2),period=date(2026,11,1),amount=Decimal('1.00'),
            category='Аренда',category_code='rent',kind='opex',source_key='existing',created_by='owner'))
        db.commit()
    closed(api)
    def operation(period,key):
        return {'paid_on':period[:7]+'-02','period':period,'amount':'1.00','direction':'out','kind':'opex','category_code':'rent',
                'category':'Аренда','account':'manual','source_key':key,'source':{},'issues':[],'planned':False,'review':False,'links':{}}
    with Session(api.app.state.engine) as db:
        batch=CashImport(tenant_id='p14',name='Обновлённая выписка',fingerprint='a'*64,created_by='owner',
            snapshot={'accounts':[],'operations':[operation('2026-11-01','existing'),operation('2026-10-01','new')],'issues':[],'balances':[]})
        db.add(batch);db.flush();identity=batch.id
        db.commit()
    result=api.post('/v3/finance/imports/'+identity+'/apply',json={'version':1})
    assert result.status_code==200,result.text
    assert result.json()['created']==1


def test_opening_after_window_start_does_not_invent_opening_balance(api):
    with Session(api.app.state.engine) as db:
        account=db.scalar(select(CashAccount).where(CashAccount.code=='manual'))
        account.opening_on=date(2026,11,3);account.opening_verified=True;account.opening_balance=1000
        db.commit()
    row=api.get('/v3/finance/calendar?months=2026-11').json()['cashflow'][0]
    assert row['opening'] is None and row['forecast'] is None


def test_journal_export_uses_the_selected_direction(api):
    from io import BytesIO
    from openpyxl import load_workbook
    assert api.post('/v3/expenses',json=expense(amount='5.01',direction='in')).status_code==201
    result=api.post('/v3/finance/export',json={'kind':'expenses','months':'2026-11','direction':'in'})
    assert result.status_code==200,result.text[:100]
    sheet=load_workbook(BytesIO(result.content)).worksheets[0]
    assert sheet.max_row==2 and Decimal(str(sheet.cell(2,5).value))==Decimal('5.01')


@pytest.mark.parametrize('role',['marketplace_manager','designer'])
@pytest.mark.parametrize('path,body',[
    ('/v3/pnl/2026-11/reopen',{'version':1,'source_hash':'a'*64,'reason':'Корректировка периода'}),
    (ROOT+'/lot-costs/missing/apply',{'version':1,'expected_version':0,'request_key':str(uuid4())}),
    (ROOT+'/payouts/wb/2026-05-04/match',{'operation_id':'missing','operation_version':1,'request_key':str(uuid4())}),
])
def test_new_write_permissions(api,role,path,body):
    api.app.state.user['roles']=[role]
    assert api.post(path,json=body).status_code==403


@pytest.mark.parametrize('path,body',[
    (ROOT+'/lot-costs/missing/apply',{'version':1,'expected_version':0,'request_key':str(uuid4())}),
    (ROOT+'/payouts/wb/2026-05-04/match',{'operation_id':'missing','operation_version':1,'request_key':str(uuid4())}),
])
def test_new_writes_report_missing_objects(api,path,body):
    assert api.post(path,json=body).status_code==404


def test_unmapped_legacy_income_is_visible_in_draft_without_changing_totals(api):
    result=api.post('/v3/expenses',json=expense(amount='76.67',direction='in',kind='other_income',category_code='wholesale'))
    assert result.status_code==201,result.text
    report=api.get('/v3/pnl?months=2026-11&fresh=true').json()['months'][0]
    assert next(item for item in report['excluded'] if item['code']=='unmapped_income')['amount']=='76.67'
    assert next(row['amount'] for row in report['rows'] if row['code']=='sales') is None


def test_receipt_accepts_current_moscow_day_before_utc_midnight(api,monkeypatch):
    from datetime import datetime,timezone
    from apps.api.services import payout_reconciliation, payout_register_v2
    monkeypatch.setattr(payout_reconciliation,'now',lambda:datetime(2026,11,15,21,30,tzinfo=timezone.utc))
    monkeypatch.setattr(payout_register_v2,'moscow_today',lambda:date(2026,11,16))
    monkeypatch.setattr(payouts_v2,'moscow_today',lambda:date(2026,11,16))
    since,_=seed_payout(api,day=date(2026,11,2))
    response=api.post(ROOT+f'/payouts/wb/{since}/received',json={'amount':'1000.01','received_on':'2026-11-16',
        'bank_account':'manual','document':'Поступление по Москве','idempotency_key':str(uuid4())})
    assert response.status_code==200,response.text
    assert response.json()['state']=='matched'


def test_plan_fact_totals_keep_known_draft_values_and_sign(api):
    assert api.post('/v3/finance/categories',json={'code':'wholesale_pnl','name':'Оптовая выручка P&L','kind':'other_income','direction':'in','pnl_code':'sales'}).status_code==201
    assert api.post('/v3/expenses',json=expense(amount='100.00',paid_on='2026-10-02',period='2026-10-01',direction='in',kind='other_income',category_code='wholesale_pnl')).status_code==201
    result=api.put(ROOT+'/budget/2026-10/plan',json={'budget_version':0,'lines':[{'code':'sales','amount':'200.00'}]})
    assert result.status_code==200,result.text
    data=api.get(ROOT+'/plan-fact/2026-10').json()
    row=next(item for item in data['totals'] if item['key']=='net_revenue')
    assert row['display_amount']=='100.00' and not row['complete']
    assert row['plan_difference']=='-100.00' and row['favorable'] is False


def test_unit_economics_explains_unlinked_revenue_in_provider_bucket(api):
    with Session(api.app.state.engine) as db:
        account=MarketplaceAccount(tenant_id='p14',provider='wb',account_key='unit-fixture',label='WB',secret_ref='fixture')
        db.add(account);db.flush()
        job=MarketplaceJob(tenant_id='p14',account_id=account.id,stream_id='unit-fixture',kind='finance',since=date(2026,10,1),until=date(2026,10,31),status='done',next_attempt_at=now())
        db.add(job);db.flush()
        db.add(MarketplaceFact(tenant_id='p14',account_id=account.id,kind='finance',source_id='unlinked-fixture',external_sku='999',day=date(2026,10,10),category='sale',quantity=1,amount=None,
            raw={'nmId':999,'sellerOperName':'Продажа','docTypeName':'Продажа','quantity':1,'retailPriceWithDisc':'100.01','forPay':'70.01'},payload_hash='f'*64,job_id=job.id))
        db.commit()
    result=api.get('/v3/finance/unit?month=2026-10')
    assert result.status_code==200,result.text
    unlinked=result.json()['sources']['unlinked']
    assert unlinked['count']==1 and unlinked['revenue']=='100.01'
    assert unlinked['by_provider']['wb']['revenue']=='100.01' and unlinked['by_provider']['ym']['revenue'] is None
