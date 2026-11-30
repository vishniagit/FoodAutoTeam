"""Native competing order/decision writers and append-only JSON evidence."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text, func
from sqlalchemy.orm import Session
from test_postgres import postgres

from apps.api.models import SKU, now
from apps.api.workspace_models import Supplier, PurchaseOrder, SalesDay
from apps.api.supplier_sku_models import SKUProcurementParameter
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceJob as Job, MarketplaceFact as Fact
from apps.api.calculation_models import CalculationRecord as Record
from apps.api.services import sales_decisions, sales_decision_metrics
from apps.api.domains.workspace_v2 import recommendations, create_orders, OrderBatch
from apps.api.services.marketplace_reports import today

USER={'id':'synthetic-buyer','tenant_id':'one','roles':['buyer']}
MANAGER={'id':'synthetic-manager','tenant_id':'one','roles':['marketplace_manager']}


def seed(engine):
    day=today()
    with Session(engine) as db:
        sku=SKU(tenant_id='one',code='NATIVE-1',name='Native synthetic',category='Тест',stock=0,cost=0,price=0,channels=['WB'],status='active')
        supplier=Supplier(tenant_id='one',name='Native supplier',country='RU',language='Русский',lead_days=7,moq=10,pack_size=10,status='active')
        account=Account(tenant_id='one',provider='wb',account_key='native',label='Native account',secret_ref='synthetic')
        db.add_all([sku,supplier,account]);db.flush()
        offer=Offer(tenant_id='one',account_id=account.id,external_sku='123',article=sku.code,sku_id=sku.id,unit_factor=1,confirmed_by='synthetic')
        parameter=SKUProcurementParameter(tenant_id='one',sku_id=sku.id,supplier_id=supplier.id,unit_price=Decimal('12.35'),
            production_days=7,delivery_days=0,moq=10,pack_units=10,shelf_life_days=180,safety_days=7,source_ref='Synthetic terms',effective_on=day)
        db.add_all([offer,parameter]);db.flush()
        for kind in ('sales','ads'):
            job=Job(tenant_id='one',account_id=account.id,stream_id='synthetic-'+kind,kind=kind,since=day-timedelta(days=29),until=day,status='done',next_attempt_at=now())
            db.add(job);db.flush()
            db.add(Fact(tenant_id='one',account_id=account.id,kind=kind,source_id=kind,external_sku='123',day=day-timedelta(days=1),
                category='sale' if kind=='sales' else '42',amount=Decimal('1000') if kind=='sales' else Decimal('300.35'),quantity=30 if kind=='sales' else 0,
                raw={},payload_hash='f'*64,job_id=job.id))
        db.add(Fact(tenant_id='one',account_id=account.id,kind='stocks',source_id='stock',external_sku='123',day=day,
            category='quantity',amount=None,quantity=0,raw={},payload_hash='a'*64,job_id='synthetic'))
        # The current stock is zero. Historical in-stock days establish a
        # denominator for the forecast and allow the recommendation to be used.
        for offset in range(1, 30):
            db.add(SalesDay(tenant_id='one', sku_id=sku.id, channel='WB', account=account.label,
                day=day-timedelta(days=offset), units=30 if offset == 1 else 0, stock=1,
                revenue=Decimal('1000') if offset == 1 else Decimal(0)))
        db.commit()
        return sku.id,offer.id


def test_competing_replenishment_batches_create_only_one_draft(postgres):
    sku,_=seed(postgres)
    with Session(postgres) as db:
        row=next(i for i in recommendations(USER,db)['items'] if i['id']==sku)
    assert row['quantity'] == 20, row['reason']
    inputs={'sku_id':sku,'sku_version':row['version'],'supplier_id':row['supplier_id'],'supplier_version':row['supplier_version'],
        'parameter_version':row['parameter_version'],'quantity':row['quantity'],'unit_cost':'12.35','expected_on':row['pipeline']['expected_on'],
        'recommendation_hash':row['recommendation_hash']}
    def write(_):
        body=OrderBatch.model_validate({'idempotency_key':str(uuid4()),'items':[inputs]})
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='15s'"))
            try:
                result=create_orders(body,USER,db)
                return result['orders'][0]['status']
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(write,range(2)))
    assert sorted(map(str,results))==['409','draft']
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.sku_id==sku))==1


def test_competing_sales_actions_and_transitions_preserve_one_history(postgres):
    _,offer=seed(postgres);start,end=sales_decision_metrics.window()
    with Session(postgres) as db:
        item=sales_decision_metrics.observations(db,MANAGER,start,end,offer_id=offer)['items'][0]
    def create(_):
        body=sales_decisions.CreateInput.model_validate({'request_key':str(uuid4()),'offer_id':offer,'kind':'ads','since':str(start),'until':str(end),
            'source_hash':item['source_hash'],'note':'Synthetic decision','due_on':str(today()+timedelta(days=3))})
        with Session(postgres) as db:
            try:
                result=sales_decisions.create(db,MANAGER,body);db.commit();return result['id']
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(create,range(2)))
    assert results.count(409)==1
    identity=next(r for r in results if isinstance(r,str))
    def transition(action):
        body=sales_decisions.EventInput.model_validate({'request_key':str(uuid4()),'revision':1,'action':action,'note':'Synthetic recorded result',
            'source_ref':'Synthetic evidence','implemented_on':str(today()) if action=='implemented' else None})
        with Session(postgres) as db:
            try:
                result=sales_decisions.transition(db,MANAGER,identity,body);db.commit();return result['revision']
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        revisions=list(pool.map(transition,['implemented','cancel']))
    assert sorted(revisions)==[2,409]
    with Session(postgres) as db:
        detail=sales_decisions.present(db,MANAGER,sales_decisions.root(db,MANAGER,identity))
        assert len(detail['history'])==2 and detail['revision']==2
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind.in_([sales_decisions.ROOT,sales_decisions.EVENT])))==2
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as conn:
            conn.execute(text("UPDATE calculation_records SET fingerprint='broken' WHERE id=:id"),{'id':identity})
