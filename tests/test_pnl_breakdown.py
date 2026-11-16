"""Source drilldown reconciles the existing P&L without changing its decisions."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from test_api import client,login
from test_pnl import values,transition
from apps.api.main import app
from apps.api.models import Audit
from apps.api.opex_models import OpexEntry,CashPayrollGrant,CashPolicy
from apps.api.expense_models import ExpenseRequest,ExpenseAccrual,ExpensePaymentAllocation
from apps.api.cash_audit_models import CashEntryRevision
from apps.api.pnl_models import PnlMonth
from apps.api.security import actor
from apps.api.services.expense_requests import digest

MONTH='2026-10';ROOT='/pnl/'+MONTH


def cash(client,amount='100.00',expected=201,**changes):
    result=client.post('/v2/finance/cash-ledger',json={'id':str(uuid4()),'paid_on':'2026-11-02','period':MONTH+'-01',
        'account':'manual','kind':'opex','category_code':'services','amount':amount,'counterparty':'Synthetic supplier',
        'note':'Synthetic invoice',**changes})
    assert result.status_code==expected,result.text
    return result.json()


def get(client,code='company_opex',extra=''):
    result=client.get(ROOT+'/breakdown?code='+code+extra)
    assert result.status_code==200,result.text
    return result.json()


def recognized(db,amount='80.00',*,code='company_opex',private=False):
    row=ExpenseRequest(tenant_id='demo',title='Synthetic recognized service',counterparty='Synthetic vendor',amount=Decimal(amount),
        pnl_code=code,allocations=[{'month':MONTH,'amount':amount}],payment_schedule=[],source_note='Accepted service invoice',documents=[],
        is_payroll=private,status='confirmed',confirmed_version=1,created_by='synthetic')
    db.add(row);db.flush()
    snapshot={'title':row.title,'counterparty':row.counterparty,'is_payroll':private,'amount':amount}
    accrual=ExpenseAccrual(tenant_id='demo',request_id=row.id,request_version=1,period=date(2026,10,1),pnl_code=code,
        amount=Decimal(amount),reference='Synthetic accepted service',snapshot=snapshot,fingerprint=digest(snapshot),created_by='synthetic')
    db.add(accrual);db.flush()
    return row,accrual


def test_categories_and_manual_bridge_reconcile_without_creating_payments(client):
    login(client)
    empty=get(client)
    assert empty['automatic_amount'] is None and empty['reconciliation']['known_amount'] is None
    assert not empty['detail_available']
    cash(client,'125.25',category_code='rent');cash(client,'74.75')
    data=get(client)
    assert (data['amount'],data['automatic_amount'],data['manual_mode'])==('200.00','200.00','auto')
    assert sum(Decimal(c['amount']) for c in data['categories'])==200
    assert {c['label'] for c in data['categories']}=={'Аренда','Услуги'}
    assert data['reconciliation']=={'basis':'automatic','known_amount':'200.00','remainder':'0.00','complete':True}
    report=client.get(ROOT).json()
    for mode,value,expected in [('add','50.00','250.00'),('replace','150.00','150.00')]:
        response=client.put(ROOT,json={'version':report['version'],'source_hash':report['source_hash'],'settings':report['settings'],
            'lines':[{'code':'company_opex','mode':mode,'amount':value,'source_note':'Explicit monthly correction','verified':False}]})
        assert response.status_code==200,response.text
        report=response.json();data=get(client)
        assert (data['amount'],data['automatic_amount'],data['manual_amount'],data['manual_mode'])==(expected,'200.00',value,mode)
        assert data['reconciliation']['known_amount']=='200.00'
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry))==2
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action.like('pnl.breakdown%')))==0


def test_linked_advance_is_subtracted_and_recognized_service_added_once(client):
    login(client);payment=cash(client)
    with Session(app.state.engine) as db:
        request,_=recognized(db)
        db.add(ExpensePaymentAllocation(tenant_id='demo',request_id=request.id,cash_entry_id=payment['id'],cash_version=1,
            cash_source_hash='synthetic',amount=40,paid_on=date(2026,11,2),reason='Linked advance',created_by='synthetic'))
        db.commit()
    data=get(client)
    assert data['automatic_amount']=='140.00'
    categories={c['code']:c for c in data['categories']}
    assert categories['ledger:services']['amount']=='60.00'
    assert categories['requests']['amount']=='80.00'
    item=categories['ledger:services']['items'][0]
    assert '100.00' in item['source_note'] and '40.00' in item['source_note']
    assert item['period']==MONTH and item['paid_on']=='2026-11-02'
    assert data['reconciliation']['remainder']=='0.00'


def test_personal_and_historical_payroll_are_one_protected_aggregate(client):
    login(client);cash(client)
    with Session(app.state.engine) as db:
        private=OpexEntry(tenant_id='demo',day=date(2026,10,2),period=date(2026,10,1),amount=70,kind='salary',category_code='salary',
            category='Hidden category',counterparty='Hidden employee',note='Private salary note',source={},created_by='synthetic')
        historic=OpexEntry(tenant_id='demo',day=date(2026,10,2),period=date(2026,10,1),amount=30,kind='opex',category_code='services',
            category='Historic private category',counterparty='Hidden former payroll',source={},created_by='synthetic')
        db.add_all([private,historic]);db.flush()
        db.add(CashEntryRevision(tenant_id='demo',entry_id=historic.id,entry_version=1,actor_hash='fixture',snapshot={'kind':'salary','category_code':'salary'}))
        request,_=recognized(db,'20.00',private=True);private_ids=[private.id,historic.id,request.id];db.commit()
    response=client.get(ROOT+'/breakdown?code=company_opex');data=response.json()
    assert response.status_code==200,response.text
    assert data['automatic_amount']=='220.00'
    group=next(c for c in data['categories'] if c['code']=='protected')
    assert group['amount']=='120.00' and group['items']==[] and group['count'] is None and not group['has_more']
    assert 'href' not in group
    assert all(identity not in response.text for identity in private_ids)
    assert all(text not in response.text for text in ('Hidden employee','Hidden former payroll','Private salary note'))
    with Session(app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='demo',subject_hash=sha256(b'private-source-reader').hexdigest(),source_ref='Synthetic personal grant'));db.commit()
    app.dependency_overrides[actor]=lambda:{'tenant_id':'demo','id':'private-source-reader','roles':['finance'],'demo':False}
    visible=client.get(ROOT+'/breakdown?code=company_opex')
    assert visible.status_code==200 and 'Hidden employee' in visible.text
    assert not any(c['code']=='protected' for c in visible.json()['categories'])


def test_virtual_cash_parts_retain_parent_links_and_their_month(client):
    login(client);row=cash(client)
    with Session(app.state.engine) as db:
        entry=db.get(OpexEntry,row['id']);entry.source={'split_key':'fixture','split':{'parts':[
            {'id':'oct','amount':'60.00','period':'2026-10-01','kind':'opex','category_code':'rent','category':'Аренда','vat':None,'direction':'out','review':False,'note':'October service'},
            {'id':'nov','amount':'40.00','period':'2026-11-01','kind':'opex','category_code':'services','category':'Услуги','vat':None,'direction':'out','review':False,'note':'November service'}]}}
        db.commit()
    data=get(client);assert data['automatic_amount']=='60.00'
    item=data['categories'][0]['items'][0]
    assert item['amount']=='60.00' and item['period']=='2026-10'
    assert 'operation='+row['id'] in item['href'] and ':oct' not in item['href']


def test_category_pages_keep_full_amount_and_read_only_access(client):
    login(client)
    with Session(app.state.engine) as db:
        for i in range(60):db.add(OpexEntry(tenant_id='demo',day=date(2026,10,2),period=date(2026,10,1),amount=1,kind='opex',
            category_code='rent',category='Аренда',counterparty='Landlord '+str(i),source={},created_by='synthetic'))
        db.commit()
    page=get(client,extra='&limit=25');group=page['categories'][0]
    assert (group['amount'],group['displayed_amount'],group['count'],len(group['items']),group['has_more'])==('60.00','25.00',60,25,True)
    second=get(client,extra='&category=ledger:rent&offset=25&limit=25')['categories'][0]
    assert not {i['id'] for i in group['items']}&{i['id'] for i in second['items']}
    assert second['amount']=='60.00' and second['offset']==25
    login(client,'analyst');assert client.get(ROOT+'/breakdown?code=company_opex').status_code==200
    login(client,'viewer');assert client.get(ROOT+'/breakdown?code=company_opex').status_code==403
    login(client);assert client.get(ROOT+'/breakdown?code=company_opex&limit=0').status_code==422
    assert client.get(ROOT+'/breakdown?code=missing').status_code==404
    assert client.get(ROOT+'/breakdown?code=company_opex&category=foreign').status_code==404


def test_closed_month_does_not_read_live_ledger_leaves(client,monkeypatch):
    login(client);cash(client)
    data=client.get(ROOT).json();response=client.put(ROOT,json=values(data));assert response.status_code==200,response.text
    frozen=response.json();response=client.post(ROOT+'/close',json={'version':frozen['version'],'source_hash':frozen['source_hash'],'reason':'Confirmed monthly close'})
    assert response.status_code==200,response.text
    cash(client,'999.00',expected=409)
    def forbidden(*_args,**_kwargs):raise AssertionError('Closed drilldown read live expense sources')
    monkeypatch.setattr('apps.api.services.pnl_breakdown.projection',forbidden)
    data=get(client)
    assert data['frozen'] and not data['detail_available'] and data['categories']==[]
    assert data['amount']=='100.00'
    assert data['reconciliation']['known_amount'] is None


def test_custom_details_are_not_counted_again_and_foreign_tenant_has_no_leaves(client):
    login(client);cash(client)
    articles=[]
    for name in ('Synthetic detail','Synthetic additional'):
        response=client.post('/pnl/articles',json={'name':name,'parent_code':'company_opex'})
        assert response.status_code==200,response.text
        articles.append(response.json())
    report=client.get(ROOT).json()
    response=client.put(ROOT,json={'version':report['version'],'source_hash':report['source_hash'],'settings':report['settings'],'lines':[],
        'custom_articles':[{'article_id':article['id'],'catalog_version':article['version'],'effect':effect,'amount':amount,'source_note':'Synthetic custom decision','verified':False}
            for article,effect,amount in zip(articles,['detail','additional'],['30.00','20.00'])]})
    assert response.status_code==200,response.text
    data=get(client)
    assert data['amount']=='100.00' and data['reconciliation']['known_amount']=='100.00'
    assert {(row['effect'],row['amount'],row['included_in_parent']) for row in data['custom_children']}=={('detail','30.00',True),('additional','20.00',False)}
    detail=get(client,'custom:'+articles[1]['id'])
    assert detail['amount']=='20.00' and detail['categories']==[]
    app.dependency_overrides[actor]=lambda:{'tenant_id':'foreign','id':'foreign-analyst','roles':['analyst'],'demo':False}
    foreign=get(client)
    assert foreign['amount'] is None and foreign['categories']==[]
    assert client.get(ROOT+'/breakdown?code=custom:'+articles[1]['id']).status_code==404


def test_advertising_respects_selected_sources_and_recognizes_requests_once(client):
    login(client);cash(client,'30.00',category_code='ads')
    with Session(app.state.engine) as db:
        recognized(db,'10.00',code='advertising');policy=CashPolicy(tenant_id='demo',ads_source='marketplace');db.add(policy);db.commit();identity=policy.id
    for policy_name,expected,bank in [('marketplace','10.00',False),('bank','40.00',True),('both','40.00',True)]:
        with Session(app.state.engine) as db:db.get(CashPolicy,identity).ads_source=policy_name;db.commit()
        data=get(client,'advertising')
        assert data['automatic_amount']==expected
        assert ('ledger:ads' in {c['code'] for c in data['categories']}) is bank
        assert sum(Decimal(c['amount']) for c in data['categories'])==Decimal(expected)
        assert data['reconciliation']['remainder']=='0.00'
        if policy_name=='both':
            row=next(row for row in client.get(ROOT).json()['rows'] if row['code']=='advertising')
            assert row['auto']['amount']=='40.00' and not row['auto']['complete']
            assert any(issue['code']=='accounts' for issue in row['auto']['issues'])
