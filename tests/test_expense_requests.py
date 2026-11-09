"""Approved expense recognition stays independent from advance/partial cash."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func,select,text
from sqlalchemy.orm import Session
from test_api import client as client

from apps.api.main import app as main_app
from apps.api.security import actor
from apps.api.domains import expense_requests as domain,approvals,cash_ledger as cash_domain,opex
from apps.api.services import expense_requests as service,pnl
from apps.api.pnl_schemas import PnlSettings
from apps.api.pnl_models import PnlMonth
from apps.api.expense_models import ExpenseRequest,ExpenseAccrual,ExpensePaymentAllocation,ExpensePaymentVoid
from apps.api.approval_policy_models import ApprovalExecution
from apps.api.models import Approval
from apps.api.opex_models import CashPayrollGrant,OpexEntry

ROOT='/v2/finance/expense-requests'
CASH='/v2/finance/cash-ledger'


@pytest.fixture
def expenses(client,monkeypatch):
    monkeypatch.setattr(service,'today',lambda:date(2026,11,5))
    user={'id':'synthetic-finance','tenant_id':'demo','roles':['finance'],'demo':False}
    app=FastAPI();app.state.engine=main_app.state.engine
    for router in (domain.router,approvals.router,cash_domain.router,opex.router):app.include_router(router)
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as api:yield api,user,main_app.state.engine


def create(api,**changes):
    body={'request_key':str(uuid4()),'title':'Услуга за октябрь','counterparty':'Synthetic service LLC','amount':'12000.00','currency':'RUB',
        'pnl_code':'company_opex','allocations':[{'month':'2026-10','amount':'12000.00'}],
        'payment_schedule':[{'id':'advance','label':'Аванс','due_on':'2026-09-15','amount':'5000.00'},
            {'id':'final','label':'Остаток','due_on':'2026-11-03','amount':'7000.00'}],
        'source_note':'Акт услуги за октябрь','documents':['Synthetic contract and act 2026-10'],**changes}
    response=api.post(ROOT,json=body);assert response.status_code==201,response.text
    return response.json(),body


def action(api,row,name,**changes):
    body={'version':row['version'],'request_key':str(uuid4()),**changes}
    if name in {'confirm','cancel'}:body.setdefault('reason','Факт проверен по документу')
    return api.post(ROOT+'/'+row['id']+'/'+name,json=body),body


def approve(api,user,row,decision='approve'):
    response,_=action(api,row,'submit');assert response.status_code==200,response.text
    current=response.json();previous=dict(user)
    user.update(id='synthetic-head',roles=['head'])
    response=api.post('/approvals/'+current['approval_id']+'/decision',json={'version':current['approval_version'],'decision':decision,'comment':'Документ проверен руководителем'})
    user.clear();user.update(previous)
    assert response.status_code==200,response.text
    return api.get(ROOT+'/'+row['id']).json()


def cash(api,amount,paid_on,**changes):
    response=api.post(CASH,json={'id':str(uuid4()),'paid_on':paid_on,'period':paid_on[:7]+'-01','amount':amount,
        'account':'manual','direction':'out','kind':'opex','category_code':'rent','counterparty':'Synthetic service LLC',**changes})
    assert response.status_code==201,response.text
    return response.json()


def pay(api,row,source,amount,**changes):
    body={'version':row['version'],'request_key':str(uuid4()),'cash_entry_id':source['id'],'cash_version':source['version'],
        'amount':amount,'reason':'Платёж явно отнесён к этому расходу',**changes}
    return api.post(ROOT+'/'+row['id']+'/payments',json=body),body


def test_service_october_advance_september_final_november_is_recognized_once(expenses):
    api,user,engine=expenses;row,body=create(api)
    assert api.post(ROOT,json=body).json()['unchanged']
    row=approve(api,user,row)
    advance=cash(api,'5000.00','2026-09-15')
    response,_=pay(api,row,advance,'5000.00',stage_id='advance');assert response.status_code==200,response.text
    row=response.json();assert row['paid']=='5000.00' and row['status']=='approved'
    with Session(engine) as db:
        assert service.allocated_payment_amounts(db,'demo',[advance['id']])=={advance['id']:Decimal('5000.00')}
        assert service.recognized_accruals(db,'demo',date(2026,9,1),date(2026,9,30))==[]
        assert service.recognized_accruals(db,'demo',date(2026,10,1),date(2026,10,31))==[]
    response,confirm_body=action(api,row,'confirm');assert response.status_code==200,response.text
    row=response.json();assert row['status']=='confirmed' and row['accruals'][0]['month']=='2026-10'
    assert api.post(ROOT+'/'+row['id']+'/confirm',json=confirm_body).json()['unchanged']
    final=cash(api,'7000.00','2026-11-03')
    response,_=pay(api,row,final,'7000.00',stage_id='final');assert response.status_code==200,response.text
    assert response.json()['remaining']=='0.00' and response.json()['paid']=='12000.00'
    assert 'approved' in {value['action'] for value in api.get(ROOT+'/'+row['id']+'/history').json()['items']}
    with Session(engine) as db:
        october=service.recognized_accruals(db,'demo',date(2026,10,1),date(2026,10,31))
        assert len(october)==1 and october[0].amount==12000
        assert service.recognized_accruals(db,'demo',date(2026,11,1),date(2026,11,30))==[]
        assert db.scalar(select(func.count()).select_from(ApprovalExecution).where(ApprovalExecution.object_type=='expense_request'))==1
        assert sum(service.allocated_payment_amounts(db,'demo').values())==12000
        from apps.api.services.pnl_sources import automatic
        for month,expected in [(9,'0.00'),(10,'12000.00'),(11,'0.00')]:
            values=automatic(db,user,date(2026,month,1),date(2026,month,28),PnlSettings(business_expenses_confirmed=True))
            assert values['rows']['company_opex']['amount']==expected


def test_future_months_are_frozen_schedule_but_only_future_forecast(expenses):
    api,user,engine=expenses
    row,_=create(api,amount='24000.00',allocations=[{'month':'2026-10','amount':'12000.00'},{'month':'2026-12','amount':'12000.00'}],payment_schedule=[])
    row=approve(api,user,row)
    response,_=action(api,row,'confirm');assert response.status_code==200,response.text
    assert len(response.json()['accruals'])==2
    with Session(engine) as db:
        assert len(service.recognized_accruals(db,'demo',date(2026,1,1),date(2026,12,31)))==1
        forecast=service.expense_forecast(db,user,date(2026,1,1),date(2026,12,31))
        assert forecast[0]['allocations']==[{'month':'2026-12','amount':'12000.00'}]


def test_partial_bank_allocation_and_multiple_expenses_preserve_unmapped_balance(expenses):
    api,user,engine=expenses
    first,_=create(api,amount='7000.00',allocations=[{'month':'2026-10','amount':'7000.00'}],payment_schedule=[])
    second,_=create(api,amount='5000.00',allocations=[{'month':'2026-10','amount':'5000.00'}],payment_schedule=[])
    first=approve(api,user,first);second=approve(api,user,second)
    source=cash(api,'10000.00','2026-09-15')
    response,_=pay(api,first,source,'5000.00');assert response.status_code==200,response.text
    with Session(engine) as db:assert service.allocated_payment_amounts(db,'demo',[source['id']])[source['id']]==5000
    response,_=pay(api,second,source,'5000.00');assert response.status_code==200,response.text
    first=api.get(ROOT+'/'+first['id']).json()
    assert pay(api,first,source,'0.01')[0].status_code==422


def test_linked_payment_edit_delete_guard_and_explicit_void_history(expenses):
    api,user,engine=expenses;row,_=create(api);row=approve(api,user,row)
    source=cash(api,'5000.00','2026-09-15')
    response,_=pay(api,row,source,'5000.00');row=response.json()
    assert api.delete(CASH+'/operations/'+source['id'],params={'version':source['version']}).status_code==409
    body={k:v for k,v in source.items() if k in {'id','paid_on','period','amount','account','direction','kind','category_code','counterparty','note','vat','planned','links'}}
    assert api.patch(CASH+'/operations/'+source['id'],json={**body,'version':source['version'],'amount':'5001.00'}).status_code==409
    allocation=row['payments'][0]['id']
    response=api.post(ROOT+'/'+row['id']+'/payments/'+allocation+'/unallocate',json={'version':row['version'],'request_key':str(uuid4()),'reason':'Исправлена ошибочная связь'})
    assert response.status_code==200,response.text
    with Session(engine) as db:
        assert service.allocated_payment_amounts(db,'demo',[source['id']])=={}
        assert db.scalar(select(func.count()).select_from(ExpensePaymentAllocation))==1
        assert db.scalar(select(func.count()).select_from(ExpensePaymentVoid))==1
    assert api.delete(CASH+'/operations/'+source['id'],params={'version':source['version']}).status_code==200


def test_rejected_and_revised_approved_terms_need_a_new_head_decision(expenses):
    api,user,engine=expenses;row,body=create(api);row=approve(api,user,row,decision='reject')
    assert row['status']=='rejected' and action(api,row,'confirm')[0].status_code==422
    response=api.patch(ROOT+'/'+row['id'],json={**body,'version':row['version'],'request_key':str(uuid4()),'title':'Исправленная услуга'})
    assert response.status_code==200,response.text
    row=approve(api,user,response.json())
    previous_approval=row['approval_id']
    response=api.patch(ROOT+'/'+row['id'],json={**body,'version':row['version'],'request_key':str(uuid4()),'counterparty':'New legal counterparty'})
    assert response.status_code==200 and response.json()['status']=='draft'
    assert action(api,response.json(),'confirm')[0].status_code==422
    with Session(engine) as db:assert db.get(Approval,previous_approval).status=='invalidated'


def test_closed_month_and_cogs_delivery_policy_block_recognition(expenses):
    api,user,engine=expenses;row,_=create(api,pnl_code='delivery');row=approve(api,user,row)
    with Session(engine) as db:
        month=PnlMonth(tenant_id='demo',month=date(2026,10,1),status='closed',settings={});db.add(month);db.commit();identity=month.id
    response,_=action(api,row,'confirm');assert response.status_code==409 and '2026-10' in response.text
    with Session(engine) as db:
        month=db.get(PnlMonth,identity);month.status='draft';month.settings={'delivery_treatment':'included_in_cogs'};db.commit()
    response,_=action(api,row,'confirm');assert response.status_code==422 and 'journal_opex' in response.text
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(ExpenseAccrual))==0


def test_signed_correction_is_immutable_and_reduces_unpaid_obligation(expenses):
    api,user,engine=expenses;row,_=create(api);row=approve(api,user,row)
    response,_=action(api,row,'confirm');assert response.status_code==200,response.text
    original=response.json()
    correction,_=create(api,amount='-2000.00',allocations=[{'month':'2026-10','amount':'-2000.00'}],payment_schedule=[],correction_of=original['id'])
    correction=approve(api,user,correction)
    response,_=action(api,correction,'confirm');assert response.status_code==200,response.text
    actual=api.get(ROOT+'/'+original['id']).json()
    assert actual['net_amount']=='10000.00' and actual['remaining']=='10000.00'
    with Session(engine) as db:
        records=service.recognized_accruals(db,'demo',date(2026,10,1),date(2026,10,31))
        assert len(records)==2 and sum(r.amount for r in records)==10000
    with engine.begin() as db:
        with pytest.raises(Exception,match='append-only'):db.execute(text('UPDATE expense_accruals SET amount=1'))


def test_full_reversal_keeps_actual_cash_and_exposes_refund_due(expenses):
    api,user,engine=expenses;row,_=create(api);row=approve(api,user,row)
    source=cash(api,'5000.00','2026-09-15')
    response,_=pay(api,row,source,'5000.00');row=response.json()
    response,_=action(api,row,'confirm');assert response.status_code==200,response.text
    original=response.json()
    correction,_=create(api,amount='-12000.00',allocations=[{'month':'2026-10','amount':'-12000.00'}],payment_schedule=[],correction_of=original['id'])
    correction=approve(api,user,correction)
    response,_=action(api,correction,'confirm');assert response.status_code==200,response.text
    actual=api.get(ROOT+'/'+original['id']).json()
    assert actual['net_amount']=='0.00' and actual['paid']=='5000.00' and actual['remaining']=='0.00' and actual['overpaid']=='5000.00'
    with Session(engine) as db:
        assert db.get(OpexEntry,source['id']).amount==5000
        assert db.scalar(select(func.count()).select_from(OpexEntry).where(OpexEntry.id==source['id']))==1


def test_correction_cannot_overreverse_one_month_using_another_month_balance(expenses):
    api,user,_=expenses
    row,_=create(api,amount='24000.00',allocations=[{'month':'2026-10','amount':'12000.00'},{'month':'2026-12','amount':'12000.00'}],payment_schedule=[])
    row=approve(api,user,row);response,_=action(api,row,'confirm');assert response.status_code==200,response.text
    correction,_=create(api,amount='-15000.00',allocations=[{'month':'2026-10','amount':'-15000.00'}],payment_schedule=[],correction_of=row['id'])
    correction=approve(api,user,correction)
    response,_=action(api,correction,'confirm');assert response.status_code==422 and 'месяце' in response.text


def test_expense_basis_changes_on_payment_void_without_exposing_private_text(expenses):
    api,user,engine=expenses;row,_=create(api);row=approve(api,user,row)
    source=cash(api,'5000.00','2026-09-15')
    response,_=pay(api,row,source,'5000.00');row=response.json()
    with Session(engine) as db:before=service.expense_source_basis(db,'demo',date(2026,9,1),date(2026,9,30))
    response=api.post(ROOT+'/'+row['id']+'/payments/'+row['payments'][0]['id']+'/unallocate',json={
        'version':row['version'],'request_key':str(uuid4()),'reason':'PRIVATE correction reason'})
    assert response.status_code==200,response.text
    with Session(engine) as db:after=service.expense_source_basis(db,'demo',date(2026,9,1),date(2026,9,30))
    assert before['fingerprint']!=after['fingerprint'] and 'PRIVATE' not in str(after)


def test_payroll_tenant_and_role_boundaries_cover_approval_and_expenses(expenses):
    api,user,engine=expenses
    body={'request_key':str(uuid4()),'title':'PRIVATE PAYROLL','counterparty':'PRIVATE PERSON','amount':'12000.00','pnl_code':'company_opex',
        'allocations':[{'month':'2026-10','amount':'12000.00'}],'source_note':'Private payroll act','is_payroll':True}
    assert api.post(ROOT,json=body).status_code==403
    from hashlib import sha256
    with Session(engine) as db:
        for subject in ('synthetic-finance','synthetic-head'):
            db.add(CashPayrollGrant(tenant_id='demo',subject_hash=sha256(subject.encode()).hexdigest(),source_ref='Synthetic personal grant'))
        db.commit()
    response=api.post(ROOT,json=body);assert response.status_code==201,response.text
    row=approve(api,user,response.json())
    user.update(id='other-finance',roles=['finance'])
    assert api.get(ROOT+'/'+row['id']).status_code==404
    assert 'PRIVATE' not in api.get('/approvals').text
    user.update(id='synthetic-finance',tenant_id='other')
    assert api.get(ROOT+'/'+row['id']).status_code==404
    user.update(tenant_id='demo',roles=['buyer'])
    assert api.get(ROOT).status_code==403


@pytest.mark.parametrize('change',[{'amount':True},{'amount':12000.1},{'pnl_code':'cogs'},{'pnl_code':'taxes'},
    {'allocations':[{'month':'2026-10','amount':'11999.99'}]},{'currency':'USD'}])
def test_invalid_requests_do_not_persist_financial_evidence(expenses,change):
    api,_,engine=expenses
    body={'request_key':str(uuid4()),'title':'Invalid expense','counterparty':'Synthetic','amount':'12000.00','pnl_code':'company_opex',
        'allocations':[{'month':'2026-10','amount':'12000.00'}],'source_note':'Synthetic act',**change}
    assert api.post(ROOT,json=body).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(ExpenseRequest))==0
