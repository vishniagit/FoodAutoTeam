"""Customer orders, explicit source attribution and currentness of money/stock."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_api import client

from apps.api.main import app as main_app
from apps.api.models import SKU
from apps.api.workspace_models import Customer, Deal, InventoryIssue
from apps.api.opex_models import OpexEntry
from apps.api.calculation_models import CalculationRecord as Record
from apps.api.domains import b2b_orders as domain
from apps.api.services import b2b_orders as service
from apps.api.security import actor

ROOT='/v2/b2b/orders'


@pytest.fixture
def orders(client):
    application=FastAPI();application.state.engine=main_app.state.engine;application.include_router(domain.router)
    user={'id':'synthetic-head','tenant_id':'demo','roles':['head'],'demo':True}
    application.dependency_overrides[actor]=lambda:user
    with Session(main_app.state.engine) as db:
        customer=Customer(tenant_id='demo',name='Synthetic buyer',company='Synthetic LLC')
        foreign=Customer(tenant_id='foreign',name='Foreign customer')
        sku=SKU(tenant_id='demo',code='B2B-TEST',name='Synthetic product',category='Тест',stock=20,cost=Decimal('100'),price=0,channels=[],status='active')
        db.add_all([customer,foreign,sku]);db.flush()
        deal=Deal(tenant_id='demo',customer_id=customer.id,title='Synthetic contract',amount=1502.50,owner_role='marketplace_manager',expected_on=service.today()+timedelta(days=7))
        db.add(deal);db.flush()
        issue=InventoryIssue(tenant_id='demo',reference='SYNTH-DISPATCH-1',sku_id=sku.id,quantity=10,purpose='Synthetic dispatch for customer',allocations=[],actor='synthetic')
        cash=OpexEntry(tenant_id='demo',day=service.today(),period=service.today().replace(day=1),amount=Decimal('1000'),category='Прочие поступления',category_code='other_income',
            kind='other_income',direction='in',counterparty=customer.company,account='manual',created_by='synthetic',planned=False,review=False)
        db.add_all([issue,cash]);db.commit()
        ids={'customer':customer.id,'sku':sku.id,'deal':deal.id,'issue':issue.id,'cash':cash.id}
    with TestClient(application) as api:
        yield api,user,ids


def create(api,ids,**changes):
    body={'request_key':str(uuid4()),'deal_id':ids['deal'],'deal_version':1,'reference':'ORDER-1','source_ref':'Signed synthetic terms',
        'delivery_on':str(service.today()+timedelta(days=7)),'payment_due_on':str(service.today()-timedelta(days=1)),
        'lines':[{'sku_id':ids['sku'],'sku_version':1,'quantity':10,'unit_price':'150.25'}],**changes}
    response=api.post(ROOT,json=body);assert response.status_code==201,response.text
    return response.json(),body


def event(api,order,action,**changes):
    body={'request_key':str(uuid4()),'revision':order['revision'],'action':action,'source_ref':'Synthetic source 123','note':'Recorded and checked by employee',
        'occurred_on':str(service.today()),**changes}
    response=api.post(ROOT+'/'+order['id']+'/events',json=body)
    return response,body


def confirmed(api,ids):
    order,_=create(api,ids)
    response,_=event(api,order,'confirm');assert response.status_code==200,response.text
    return response.json()


def dispatch(api,order,ids,quantity=4):
    source=api.get(ROOT+'/issue-options',params={'sku_id':ids['sku']}).json()['items'][0]
    response,body=event(api,order,'shipment',sku_id=ids['sku'],quantity=quantity,inventory_issue_id=ids['issue'],source_hash=source['source_hash'])
    assert response.status_code==200,response.text
    return response.json(),body


def payment(api,order,ids,amount='250.10',**changes):
    source=api.get(ROOT+'/cash-options').json()['items'][0]
    response,body=event(api,order,'payment',cash_entry_id=source['id'],source_hash=source['source_hash'],amount=amount,
        customer_id=ids['customer'],attribution='confirmed_customer_order',**changes)
    return response,body


def test_order_links_crm_prices_partial_dispatch_and_existing_cash(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids)
    assert order['lines'][0]['shipped_quantity']==4 and order['lines'][0]['remaining_quantity']==6
    assert order['summary']['shipped_value']=='601.00' and order['summary']['contribution']=='201.00'
    response,_=payment(api,order,ids);assert response.status_code==200,response.text
    paid=response.json();assert paid['summary']['paid']=='250.10' and paid['summary']['receivable']=='350.90'
    assert paid['summary']['overdue_receivable']=='350.90' and paid['summary']['remaining_payment']=='1252.40'
    with Session(main_app.state.engine) as db:
        assert db.get(SKU,ids['sku']).stock==20  # No second inventory decrement.
        assert db.scalar(select(func.count()).select_from(OpexEntry).where(OpexEntry.id==ids['cash']))==1


def test_idempotent_create_event_and_number_conflict(orders):
    api,user,ids=orders;order,body=create(api,ids)
    repeated=api.post(ROOT,json=body);assert repeated.status_code==201 and repeated.json()['unchanged']
    assert api.post(ROOT,json={**body,'note':'Changed meaning'}).status_code==409
    assert api.post(ROOT,json={**body,'request_key':str(uuid4())}).status_code==409
    confirmed_order,request=event(api,order,'confirm');assert confirmed_order.status_code==200
    assert api.post(ROOT+'/'+order['id']+'/events',json=request).json()['unchanged']


def test_payment_requires_explicit_same_customer_order_attribution(orders):
    api,user,ids=orders;order=confirmed(api,ids)
    source=api.get(ROOT+'/cash-options').json()['items'][0]
    response,_=event(api,order,'payment',cash_entry_id=source['id'],source_hash=source['source_hash'],amount='100')
    assert response.status_code==422 and 'явно подтвердить' in response.text
    response,_=event(api,order,'payment',cash_entry_id=source['id'],source_hash=source['source_hash'],amount='100',customer_id='wrong',attribution='confirmed_customer_order')
    assert response.status_code==422


def test_cash_and_inventory_sources_cannot_be_allocated_twice(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids,10)
    response,_=payment(api,order,ids,'900');assert response.status_code==200,response.text
    other,_=create(api,ids,reference='ORDER-2');response,_=event(api,other,'confirm');other=response.json()
    source=api.get(ROOT+'/issue-options',params={'sku_id':ids['sku']}).json()['items'][0]
    response,_=event(api,other,'shipment',sku_id=ids['sku'],quantity=1,inventory_issue_id=ids['issue'],source_hash=source['source_hash'])
    assert response.status_code==422
    response,_=payment(api,other,ids,'100.01');assert response.status_code==422


def test_source_changes_turn_financial_result_unknown_until_explicit_void(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids)
    response,_=payment(api,order,ids);order=response.json()
    with Session(main_app.state.engine) as db:
        source=db.get(OpexEntry,ids['cash']);source.amount=999;source.version+=1;db.commit()
    actual=api.get(ROOT+'/'+order['id']).json()
    assert not actual['summary']['complete'] and actual['summary']['paid'] is None and actual['summary']['receivable'] is None
    assert actual['summary']['known_paid']=='0.00' and actual['summary']['warnings']
    target=actual['payments'][0]['id']
    response,_=event(api,actual,'payment_void',target_event_id=target)
    assert response.status_code==200,response.text
    assert response.json()['summary']['complete'] and response.json()['summary']['paid']=='0.00'


def test_complete_order_can_receive_later_payment_and_repeat_uses_same_client(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids,10)
    response,_=event(api,order,'complete');assert response.status_code==200,response.text
    completed=response.json();assert completed['status']=='completed' and completed['summary']['receivable']=='1502.50'
    response,_=payment(api,completed,ids);assert response.status_code==200,response.text
    assert response.json()['status']=='completed'
    repeat,_=create(api,ids,reference='ORDER-2',repeat_of=order['id'])
    assert repeat['repeat_of']==order['id'] and repeat['customer_id']==ids['customer']


def test_customer_orders_do_not_expose_costs_to_crm_manager(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids)
    user['roles']=['marketplace_manager']
    response=api.get(ROOT+'/'+order['id']);assert response.status_code==200
    result=response.json();assert 'contribution' not in result['summary'] and 'cogs' not in result['summary']
    assert 'unit_cost' not in str(result)
    assert api.get(ROOT+'/cash-options').status_code==403
    assert event(api,result,'payment',amount='1')[0].status_code==403
    user['roles']=['finance']
    assert api.get(ROOT+'/'+order['id']).status_code==200
    assert api.post(ROOT,json={'request_key':str(uuid4()),'deal_id':ids['deal'],'deal_version':1,'reference':'FINANCE-NEW','source_ref':'No sales authority',
        'delivery_on':str(service.today()),'payment_due_on':str(service.today()),'lines':[{'sku_id':ids['sku'],'sku_version':1,'quantity':1,'unit_price':'100'}]}).status_code==403


def test_tenant_isolation_stale_versions_and_source_hashes(orders):
    api,user,ids=orders;order=confirmed(api,ids)
    assert event(api,{**order,'revision':1},'cancel')[0].status_code==409
    source=api.get(ROOT+'/cash-options').json()['items'][0]
    response,_=event(api,order,'payment',cash_entry_id=source['id'],source_hash='f'*64,amount='100',customer_id=ids['customer'],attribution='confirmed_customer_order')
    assert response.status_code==409
    user['tenant_id']='foreign'
    assert api.get(ROOT).json()['items']==[] and api.get(ROOT+'/'+order['id']).status_code==404
    assert api.get(ROOT+'/issue-options',params={'sku_id':ids['sku']}).status_code==404


def test_history_is_immutable_and_draft_cancellation_does_not_change_crm_or_stock(orders):
    api,user,ids=orders;order,_=create(api,ids)
    response,_=event(api,order,'cancel');assert response.status_code==200,response.text
    with Session(main_app.state.engine) as db:
        assert db.get(SKU,ids['sku']).stock==20 and db.get(Deal,ids['deal']).version==1
    with main_app.state.engine.begin() as conn:
        with pytest.raises(Exception,match='append-only'):conn.execute(text('DELETE FROM calculation_records WHERE id=:id'),{'id':order['id']})


def test_listing_reads_latest_revisions_in_one_page_and_keeps_financial_totals(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids)
    response=api.get(ROOT,params={'deal_id':ids['deal']});assert response.status_code==200,response.text
    row=response.json()['items'][0]
    assert row['id']==order['id'] and row['revision']==3 and row['summary']['shipped_value']=='601.00'


def test_draft_edit_preserves_original_prices_and_confirmed_order_cannot_be_rewritten(orders):
    api,user,ids=orders;order,_=create(api,ids)
    response,_=event(api,order,'revise',delivery_on=str(service.today()+timedelta(days=3)),payment_due_on=str(service.today()+timedelta(days=5)),
        lines=[{'sku_id':ids['sku'],'sku_version':1,'quantity':3,'unit_price':'200.75'}])
    assert response.status_code==200,response.text
    revised=response.json();assert revised['summary']['total']=='602.25' and revised['revision']==2
    with Session(main_app.state.engine) as db:
        original=db.get(Record,order['id']).snapshot['state']['lines'][0]
        assert original['unit_price']=='150.25' and original['quantity']==10
    assert event(api,order,'confirm')[0].status_code==409
    response,_=event(api,revised,'confirm');assert response.status_code==200
    assert event(api,response.json(),'revise',delivery_on=str(service.today()),payment_due_on=str(service.today()),
        lines=[{'sku_id':ids['sku'],'sku_version':1,'quantity':1,'unit_price':'1'}])[0].status_code==422


def test_repeat_rechecks_completed_dispatch_and_reopen_allows_explicit_reconciliation(orders):
    api,user,ids=orders;order=confirmed(api,ids);order,_=dispatch(api,order,ids,10)
    response,_=event(api,order,'complete');assert response.status_code==200,response.text
    order=response.json()
    with Session(main_app.state.engine) as db:
        db.get(InventoryIssue,ids['issue']).purpose='Source corrected after completion';db.commit()
    body={'request_key':str(uuid4()),'deal_id':ids['deal'],'deal_version':1,'reference':'ORDER-REPEAT','source_ref':'Repeat terms',
        'delivery_on':str(service.today()),'payment_due_on':str(service.today()),'repeat_of':order['id'],
        'lines':[{'sku_id':ids['sku'],'sku_version':1,'quantity':1,'unit_price':'150.25'}]}
    assert api.post(ROOT,json=body).status_code==409
    response,_=event(api,order,'reopen');assert response.status_code==200,response.text
    reopened=response.json();assert reopened['status']=='confirmed'
    assert reopened['lines'][0]['unit_price']=='150.25'
    response,_=event(api,reopened,'shipment_void',target_event_id=reopened['shipments'][0]['id']);assert response.status_code==200,response.text
    linked,_=dispatch(api,response.json(),ids,10)
    response,_=event(api,linked,'complete');assert response.status_code==200,response.text
    repeated=api.post(ROOT,json={**body,'request_key':str(uuid4())})
    assert repeated.status_code==201,repeated.text


@pytest.mark.parametrize('blocked_source',['lost_deal','archived_customer'])
def test_confirm_rechecks_current_client_and_deal_without_appending_evidence(orders,blocked_source):
    api,user,ids=orders;order,_=create(api,ids)
    with Session(main_app.state.engine) as db:
        if blocked_source=='lost_deal': db.get(Deal,ids['deal']).stage='lost'
        else: db.get(Customer,ids['customer']).active=False
        db.commit()
    response,_=event(api,order,'confirm')
    assert response.status_code==422,response.text
    expected='Сделка проиграна' if blocked_source=='lost_deal' else 'Клиент архивирован'
    assert expected in response.json()['detail']
    current=api.get(ROOT+'/'+order['id']).json()
    assert current['status']=='draft' and current['revision']==1 and len(current['history'])==1


@pytest.mark.parametrize('blocked_source',['lost_deal','archived_customer'])
def test_existing_confirmed_order_still_allows_fulfilment_payment_and_reconciliation(orders,blocked_source):
    api,user,ids=orders;order=confirmed(api,ids)
    with Session(main_app.state.engine) as db:
        if blocked_source=='lost_deal': db.get(Deal,ids['deal']).stage='lost'
        else: db.get(Customer,ids['customer']).active=False
        db.commit()
    dispatched,_=dispatch(api,order,ids,4)
    response,_=payment(api,dispatched,ids)
    assert response.status_code==200,response.text
    paid=response.json();assert paid['summary']['paid']=='250.10' and paid['summary']['receivable']=='350.90'
    response,_=event(api,paid,'payment_void',target_event_id=paid['payments'][0]['id'])
    assert response.status_code==200,response.text
    unpaid=response.json()
    response,_=event(api,unpaid,'shipment_void',target_event_id=unpaid['shipments'][0]['id'])
    assert response.status_code==200,response.text
    reconciled=response.json()
    assert reconciled['status']=='confirmed' and reconciled['summary']['paid']=='0.00' and reconciled['summary']['shipped_value']=='0.00'


@pytest.mark.parametrize('changes',[{'lines':[{'sku_id':'none','sku_version':1,'quantity':1,'unit_price':1.2}]},{'deal_version':True},{'source_ref':'  '},{'lines':[]}])
def test_invalid_order_input_never_creates_evidence(orders,changes):
    api,user,ids=orders
    body={'request_key':str(uuid4()),'deal_id':ids['deal'],'deal_version':1,'reference':'ORDER-INVALID','source_ref':'Synthetic document',
        'delivery_on':str(service.today()),'payment_due_on':str(service.today()),'lines':[{'sku_id':ids['sku'],'sku_version':1,'quantity':1,'unit_price':'100'}],**changes}
    assert api.post(ROOT,json=body).status_code==422
    with Session(main_app.state.engine) as db:assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==service.ROOT))==0
