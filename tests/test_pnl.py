"""Monthly P&L forms: real sources, exact arithmetic, manual provenance and closes."""
import json
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from pydantic import ValidationError
import pytest
from sqlalchemy import select,text,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now,SKU
from apps.api.pnl_models import PnlMonth,PnlManualLine,PnlRevision
from apps.api.opex_models import OpexEntry,CashPolicy
from apps.api.services import pnl
from apps.api.pnl_schemas import PnlSave
from apps.api.security import actor
from test_api import client,login
from test_money_v2 import seed,money

MONTH='2026-09';PATH='/v3/finance/advanced/budget/'+MONTH


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):monkeypatch.setattr(pnl,'today',lambda:date(2026,10,24))


def get(client):
    login(client);response=client.get(PATH);assert response.status_code==200,response.text
    return response.json()


def values(data,**changes):
    totals={code:'0.00' for code in pnl.LABELS}
    totals.update(sales='1000.12',returns='100.11',cogs='300.01',marketplace_costs='100.00',compensation='10.00',advertising='50.00',company_opex='100.00',depreciation='20.00',interest='10.00',taxes='30.00');totals.update(changes)
    return {'version':data['version'],'source_hash':data['source_hash'],
            'settings':{**data['settings'],'tax_regime':'Режим подтверждён бухгалтером','vat_status':'not_payer','business_expenses_confirmed':True,'delivery_treatment':'included_in_cogs','self_buyouts':'as_source'},
            'lines':[{'code':code,'mode':'replace','amount':amount,'source_note':'Подтверждённый документ за сентябрь','verified':True} for code,amount in totals.items()]}


def saved(client,body,month=MONTH):
    user = app.dependency_overrides.get(actor, lambda: {'id': 'demo:head', 'tenant_id': 'demo', 'roles': ['head']})()
    with Session(client.app.state.engine) as db:
        result = pnl.save(db, user, month, PnlSave.model_validate(body))
        db.commit()
        return result


def transition(client,action,data,month=MONTH):return client.post(f'/v3/pnl/{month}/{action}',json={'version':data['version'],'source_hash':data['source_hash'],'reason':'Подтверждённая проверка месяца'})


def test_empty_sources_remain_unknown_and_get_never_creates_a_book(client):
    data=get(client)
    assert data['version']==0 and not data['can_close']
    assert next(r for r in data['rows'] if r['code']=='sales')['amount'] is None
    assert next(r for r in data['totals'] if r['key']=='net_profit')['amount'] is None
    assert next(r for r in data['rows'] if r['code']=='taxes')['auto']['amount'] is None
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlMonth))==0


def test_missing_inputs_explain_the_document_or_source_and_never_claim_zero(client):
    data=get(client)
    for row in data['rows']:
        assert row['status']=='missing' and row['issues'] and row['auto']['calculation']
        assert all(issue['title'] and issue['href'].startswith('/') for issue in row['issues'])
    assert all(total['known_count']==0 and total['row_codes'] and total['amount'] is None for total in data['totals'])
    rows={r['code']:r for r in data['rows']}
    assert 'ЕНП' in rows['taxes']['issues'][0]['title']
    assert rows['advertising']['issues'][-1]['code']=='ads_source'


def test_product_breakdown_reconciles_kopeck_rounding_without_changing_source_total():
    from apps.api.services.pnl_sources import describe
    from apps.api.pnl_schemas import PnlSettings
    rows={code:{'amount':None,'complete':False,'href':'/finance'} for code in pnl.LABELS}
    rows['cogs']['amount']='2.01'
    finance={'gaps':[],'total':{'cogs':'2.010000'},'products':[{'code':code,'name':code,'cogs':'1.005000','units':1} for code in ('A','B')]}
    describe(None,{},date(2026,9,1),date(2026,9,30),PnlSettings(),finance,[],rows,[],{'ads_source':'unresolved','unresolved_out':{'count':0}},True)
    parts=rows['cogs']['details']
    assert rows['cogs']['amount']=='2.01' and sum(Decimal(p['amount']) for p in parts)==Decimal('2.01')
    assert parts[-1]['label']=='Округление разбивки до копеек' and parts[-1]['amount']=='0.01'


def test_manual_verified_total_resolves_the_gap_but_keeps_source_warning(client):
    report=saved(client,values(get(client)))
    rows={r['code']:r for r in report['rows']}
    assert rows['sales']['status']=='complete' and not rows['sales']['issues']
    assert rows['sales']['auto']['issues'] and rows['sales']['auto']['amount'] is None
    assert rows['delivery']['status']=='confirmed_zero'
    assert next(t for t in report['totals'] if t['key']=='net_profit')['known_count']==len(report['rows'])


def test_exact_manual_form_and_no_existing_finance_mutations(client):
    data=get(client)
    with Session(app.state.engine) as db:before={s.id:s.cost for s in db.scalars(select(SKU))}
    report=saved(client,values(data));totals={r['key']:r for r in report['totals']}
    assert totals['net_revenue']['amount']=='900.01' and totals['gross_profit']['amount']=='600.00'
    assert totals['ebitda']['amount']=='360.00' and totals['operating_profit']['amount']=='340.00' and totals['net_profit']['amount']=='300.00'
    assert report['can_close'] and report['version']==1
    with Session(app.state.engine) as db:assert before=={s.id:s.cost for s in db.scalars(select(SKU))}
    with pytest.raises(HTTPException) as raised:
        saved(client, values(data))
    assert raised.value.status_code == 409


def test_real_autofill_sales_returns_and_retention_reconcile(client):
    day=date(2026,9,15)
    sold={'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'nmId':123,'retailPriceWithDisc':1000,'forPay':800}
    returned={**sold,'docTypeName':'Возврат','sellerOperName':'Возврат','retailPriceWithDisc':100,'forPay':80}
    posting={'total_amount':money(180),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'sale_amount':money(200),'sale_commission':money(-20)}}]}}
    seed([('wb','finance','123',day,'unclassified',None,None,sold),('wb','finance','123',day,'unclassified',None,None,returned),('ozon','finance','456',day,'unclassified',None,None,posting)],date(2026,9,1),date(2026,9,30),wb_finance=True)
    data=get(client);rows={r['code']:r for r in data['rows']}
    assert rows['sales']['auto']['amount']=='1200.00' and rows['returns']['auto']['amount']=='100.00'
    assert rows['marketplace_costs']['auto']['amount']=='200.00'
    assert rows['sales']['auto']['complete'] and not rows['advertising']['auto']['complete']
    assert sum(Decimal(p['amount']) for p in rows['sales']['auto']['details'])==Decimal('1200.00')
    assert sum(Decimal(p['amount']) for p in rows['returns']['auto']['details'])==Decimal('100.00')
    assert sum(Decimal(p['amount']) for p in rows['marketplace_costs']['auto']['details'])==Decimal('200.00')


def test_operational_wb_sales_are_explicitly_partial_for_accrual_pnl(client):
    seed([('wb','sales','123',date(2026,9,15),'sale',Decimal('1000.12'),1,{'forPay':'800.00'})],date(2026,9,1),date(2026,9,30))
    row=next(r for r in get(client)['rows'] if r['code']=='sales')
    assert row['amount']=='1000.12' and row['status']=='partial' and not row['complete']
    assert any('оперативные' in issue['title'] for issue in row['issues'])


def test_manual_add_and_replace_are_different_and_missing_inputs_do_not_become_zero(client):
    data=get(client);body=values(data)
    body['lines']=[{'code':'sales','mode':'add','amount':'10.00','source_note':'Дополнение','verified':True}]
    report=saved(client,body)
    assert next(r for r in report['rows'] if r['code']=='sales')['amount'] is None
    assert not report['can_close']
    row=next(r for r in report['rows'] if r['code']=='sales');assert row['manual']['mode']=='add'


@pytest.mark.parametrize('change',[{'amount':None},{'source_note':''},{'amount':True},{'amount':1.1},{'code':'salary'},{'code':'loan_principal'}])
def test_invalid_manual_values_and_non_pnl_articles_are_rejected(client,change):
    data=get(client);body=values(data);body['lines'][0].update(change)
    with pytest.raises((ValidationError, HTTPException)) as raised:
        saved(client, body)
    if isinstance(raised.value, HTTPException):
        assert raised.value.status_code == 422
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlMonth))==0


def test_unverified_money_does_not_certify_profit(client):
    data=get(client);body=values(data);body['lines'][0]['verified']=False
    report=saved(client,body)
    assert not report['can_close'] and next(r for r in report['totals'] if r['key']=='net_profit')['amount'] is None
    assert transition(client,'close',report).status_code==422


def test_payments_principal_and_tax_cash_are_not_automatically_recognized_as_pnl(client):
    get(client)
    with Session(app.state.engine) as db:
        for kind,code,amount in [('financing','financing','5000'),('cogs_payment','production','1000'),('tax','tax','123.45'),('salary','salary','300'),('opex','rent','50')]:
            db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal(amount),category=code,category_code=code,kind=kind,created_by='fixture',note='Private payroll person' if kind=='salary' else ''))
        db.commit()
    response=client.get(PATH);data=response.json();rows={r['code']:r for r in data['rows']}
    assert rows['sales']['auto']['amount'] is None and rows['taxes']['auto']['amount'] is None
    assert data['bank_tax_payments']=='123.45' and rows['company_opex']['auto']['amount']=='350.00'
    assert 'details' not in rows['company_opex']['auto'] and 'Private payroll person' not in response.text


def test_shipping_setting_prevents_duplicate_recognition(client):
    data=get(client)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal(50),category='delivery',category_code='delivery',kind='opex',created_by='fixture'));db.commit()
    data=client.get(PATH).json();body=values(data);body['lines']=[]
    report=saved(client,body);assert next(r for r in report['rows'] if r['code']=='delivery')['auto']['amount']=='0.00'
    body={**body,'version':report['version'],'source_hash':report['source_hash'],'settings':{**report['settings'],'delivery_treatment':'journal_opex'}}
    report=saved(client,body);assert next(r for r in report['rows'] if r['code']=='delivery')['auto']['amount']=='50.00'


def test_changed_automatic_sources_block_stale_save(client):
    data=get(client)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),amount=Decimal(123),category='rent',category_code='rent',kind='opex',created_by='fixture'));db.commit()
    with pytest.raises(HTTPException) as raised:
        saved(client, values(data))
    assert raised.value.status_code == 409


def test_closing_freezes_values_reopening_keeps_immutable_history(client):
    report=saved(client,values(get(client)));response=transition(client,'close',report);assert response.status_code==200,response.text
    closed = get(client)
    assert closed['status']=='closed' and closed['history_count']==1
    with pytest.raises(HTTPException) as raised:
        saved(client, values(closed))
    assert raised.value.status_code == 409
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),amount=Decimal(99),category='rent',category_code='rent',kind='opex',created_by='fixture'));db.commit()
    assert next(r for r in client.get(PATH).json()['totals'] if r['key']=='net_profit')['amount']=='300.00'
    reopened=transition(client,'reopen',closed);assert reopened.status_code==200,reopened.text
    draft = get(client)
    assert draft['status']=='draft' and draft['version']>closed['version']
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count(PnlRevision.id))) == 2
    with pytest.raises(Exception):
        with app.state.engine.begin() as db:db.execute(text("UPDATE pnl_revisions SET reason='changed'"))


def test_frozen_evidence_keeps_marketplace_breakdown_and_omits_payroll_details(client,monkeypatch):
    sold={'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'nmId':123,'retailPriceWithDisc':1000,'forPay':800}
    seed([('wb','finance','123',date(2026,9,15),'unclassified',None,None,sold)],date(2026,9,1),date(2026,9,30),wb_finance=True)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal(50),category='salary',category_code='salary',kind='salary',note='Private payroll person',created_by='fixture'));db.commit()
    monkeypatch.setattr('apps.api.services.cash_ledger.can_payroll',lambda *_:True)
    data=get(client);assert next(r for r in data['rows'] if r['code']=='company_opex')['auto']['details']
    report=saved(client,values(data));closed=transition(client,'close',report);assert closed.status_code==200,closed.text
    monkeypatch.setattr('apps.api.services.cash_ledger.can_payroll',lambda *_:False)
    result=client.get(PATH);rows={r['code']:r for r in result.json()['rows']}
    assert sum(Decimal(p['amount']) for p in rows['sales']['auto']['details'] if p['amount'] is not None)==Decimal('1000.00')
    assert 'details' not in rows['company_opex']['auto'] and 'Private payroll person' not in result.text


def test_month_and_tenant_boundaries_and_read_only_rights(client):
    get(client)
    for month in ('2026-00','2026-13','bad','1999-12'):assert client.get(f'/v3/finance/advanced/budget/{month}').status_code==422
    own=saved(client,values(client.get(PATH).json()))
    login(client,'viewer');assert client.get(PATH).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'other','tenant_id':'other','roles':['finance']}
    other=client.get(PATH);assert other.status_code==200 and other.json()['version']==0
    with pytest.raises(HTTPException) as raised:
        saved(client, values(own))
    assert raised.value.status_code == 409


def test_tampered_closed_cache_is_never_presented_as_verified(client):
    report=saved(client,values(get(client)));assert transition(client,'close',report).status_code==200
    with Session(app.state.engine) as db:
        book=db.scalar(select(PnlMonth).where(PnlMonth.tenant_id=='demo'))
        book.closed_snapshot={**book.closed_snapshot,'month':'1999-01'};db.commit()
    assert client.get(PATH).status_code==409


def custom(data,entry,**changes):
    parent=next(row for row in data['rows'] if row['code']==entry['parent_code'])
    return {'article_id':entry['id'],'catalog_version':entry['version'],'effect':'additional','amount':'20.01','source_note':'Акт за сентябрь','verified':True,'source_proof':parent['source_proof'],**changes}


def edit_custom(client,data,items):
    return saved(client,{'version':data['version'],'source_hash':data['source_hash'],'settings':data['settings'],'lines':[],'custom_articles':items})
