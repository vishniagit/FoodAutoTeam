"""Native append-only order history and competing cash attribution writers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_postgres import postgres

from apps.api.models import SKU
from apps.api.workspace_models import Customer, Deal
from apps.api.opex_models import OpexEntry
from apps.api.calculation_models import CalculationRecord as Record
from apps.api.services import b2b_orders as service

USER={'id':'native-b2b','tenant_id':'one','roles':['head']}


def setup(engine):
    with Session(engine) as db:
        customer=Customer(tenant_id='one',name='Native customer',company='Native LLC')
        sku=SKU(tenant_id='one',code='B2B-PG',name='Native SKU',category='Тест',stock=0,cost=Decimal(10),price=0,channels=[],status='active')
        db.add_all([customer,sku]);db.flush()
        deal=Deal(tenant_id='one',customer_id=customer.id,title='Native deal',amount=Decimal(150),expected_on=service.today()+timedelta(days=7),owner_role='marketplace_manager')
        cash=OpexEntry(tenant_id='one',day=service.today(),period=service.today().replace(day=1),amount=Decimal(100),category='Прочие поступления',
            category_code='other_income',kind='other_income',direction='in',counterparty=customer.company,account='manual',created_by='synthetic')
        db.add_all([deal,cash]);db.commit()
        return {'deal':deal.id,'sku':sku.id,'cash':cash.id,'customer':customer.id}


def create(engine,ids,reference):
    body=service.CreateInput.model_validate({'request_key':str(uuid4()),'deal_id':ids['deal'],'deal_version':1,'reference':reference,
        'source_ref':'Native confirmed terms','delivery_on':str(service.today()+timedelta(days=7)),'payment_due_on':str(service.today()),
        'lines':[{'sku_id':ids['sku'],'sku_version':1,'quantity':1,'unit_price':'150'}]})
    with Session(engine) as db:
        result=service.create(db,USER,body);db.commit();return result


def event(engine,order,action,**changes):
    body=service.EventInput.model_validate({'request_key':str(uuid4()),'revision':order['revision'],'action':action,
        'source_ref':'Native source','note':'Native confirmed action','occurred_on':str(service.today()),**changes})
    with Session(engine) as db:
        try:
            result=service.transition(db,USER,order['id'],body);db.commit();return result
        except HTTPException as error:
            db.rollback();return error.status_code


def test_b2b_native_revision_lock_and_bounded_listing(postgres):
    ids=setup(postgres);order=create(postgres,ids,'ORDER-NATIVE-1')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:event(postgres,order,'confirm'),range(2)))
    assert sum(result==409 for result in results)==1
    with Session(postgres) as db:
        listed=service.listing(db,USER)['items']
        assert len(listed)==1 and listed[0]['revision']==2 and listed[0]['status']=='confirmed'
        assert len(service.chain(db,USER,service.root(db,USER,order['id'])))==2


def test_b2b_native_shared_cash_cannot_be_overallocated(postgres):
    ids=setup(postgres)
    orders=[create(postgres,ids,'ORDER-NATIVE-'+str(i)) for i in (1,2)]
    orders=[event(postgres,order,'confirm') for order in orders]
    with Session(postgres) as db:
        source=service.cash_options(db,USER)['items'][0]
    def pay(order):
        return event(postgres,order,'payment',cash_entry_id=source['id'],source_hash=source['source_hash'],amount='75',
            customer_id=ids['customer'],attribution='confirmed_customer_order')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(pay,orders))
    assert sum(result==422 for result in results)==1
    with Session(postgres) as db:
        paid=sum((Decimal(order['summary']['paid']) for order in service.listing(db,USER)['items']),Decimal(0))
        assert paid==75
        assert db.scalar(select(func.count()).select_from(Record).where(Record.snapshot['action'].as_string()=='payment'))==1
