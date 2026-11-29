"""Independent acceptance regressions for stock timing and decision evidence."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from test_sales_decisions import commercial, create_action, observed, create_body, ROOT

from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.opex_models import CashPolicy
from apps.api.shipment_models import ShipmentPlan
from apps.api.supplier_sku_models import SKUProcurementParameter
from apps.api.workspace_models import SalesDay, Supplier
from apps.api.services import replenishment, onec_stock
from apps.api.services.marketplace_reports import today


def projection():
    product={'id':'review','code':'REVIEW','name':'Review product','version':1,
        'channels':{'wb':{'units':30,'stock':0,'sales_complete':True,'stock_fresh':True}}}
    line={'id':'review','code':'REVIEW','name':'Review product','version':1,'lead_days':5,'target_days':15,
        'moq':1,'pack_size':1,'quantity':20,'estimate_quantity':20,'parameters_complete':True,
        'reason':None,'supplier_id':'supplier','units_30':30}
    evidence={'today':today(),'own':{'physical':5,'available':5,'unavailable':0,'tracked':0,
        'quarantined':0,'expired':0,'consistent':True,'reserved_shipments':0,'free':5,'over_reserved':False},
        'orders':[],'lots':[],'quotes':[],'shipments':[],'warehouse_as_of':None}
    return line,product,evidence


def test_delivery_after_new_order_lead_does_not_hide_intermediate_stockout():
    line,product,evidence=projection()
    evidence['orders']=[{'id':'later','status':'approved','outstanding':20,
        'expected_on':str(today()+timedelta(days=15)),'overdue':False}]
    result=replenishment.project(line,product,evidence)
    # Own stock lasts five days. The existing order arrives only on day 15.
    # A zero net total for day 20 must not claim sufficient stock throughout.
    assert not result['enough'], result


def test_unconfirmed_offer_factor_cannot_establish_confirmed_profit(client,commercial):
    _,offers=commercial
    with Session(app.state.engine) as db:
        db.get(Offer,offers[0]).confirmed_by=None
        db.commit()
    row=next(i for i in observed(client) if i['offer_id']==offers[0])
    assert not row['financial']['complete'] and row['financial']['profit'] is None, row


def test_bank_advertising_without_offer_allocation_cannot_establish_offer_profit(client,commercial):
    with Session(app.state.engine) as db:
        db.scalar(select(CashPolicy).where(CashPolicy.tenant_id=='demo')).ads_source='bank'
        db.commit()
    for row in observed(client):
        assert not row['financial']['complete'] and row['financial']['profit'] is None, row


def test_completing_generic_task_does_not_finish_the_business_decision(client,commercial):
    action,request=create_action(client)
    with Session(app.state.engine) as db:
        db.get(Task,action['task_id']).status='done'
        db.commit()
    # A task may be completed via its generic UI; the decision is still proposed.
    assert client.get(ROOT+'/actions/'+action['id']).json()['status']=='proposed'
    fresh=next(i for i in observed(client) if i['offer_id']==action['offer_id'])
    response=client.post(ROOT+'/actions',json=create_body(fresh))
    assert response.status_code==409,response.text


def test_different_accounts_on_same_marketplace_cannot_cover_each_others_deficit(client,commercial):
    sku,offers=commercial;day=today()
    with Session(app.state.engine) as db:
        supplier=Supplier(tenant_id='demo',name='Review supplier',country='RU',language='Русский',status='active',lead_days=5,moq=1,pack_size=1)
        db.add(supplier);db.flush()
        db.add(SKUProcurementParameter(tenant_id='demo',sku_id=sku,supplier_id=supplier.id,unit_price=10,
            production_days=5,delivery_days=0,moq=1,pack_units=1,shelf_life_days=180,safety_days=5,
            source_ref='Review terms',effective_on=day))
        for index,offer_id in enumerate(offers):
            offer=db.get(Offer,offer_id)
            capture = Job(tenant_id='demo', account_id=offer.account_id, stream_id=f'review-{index}', kind='sales',
                          since=day-timedelta(days=29), until=day, status='done', next_attempt_at=now())
            db.add(capture)
            db.flush()
            fact=db.scalar(select(Fact).where(Fact.kind=='stocks',Fact.account_id==offer.account_id))
            fact.quantity=1000 if index==0 else 0
            fact.day=day
            for offset in range(1, 30):
                sold_on = day - timedelta(days=offset)
                db.add(Fact(tenant_id='demo', account_id=offer.account_id, kind='sales', category='sale',
                            source_id=f'review-sale-{offset}', external_sku=offer.external_sku, day=sold_on,
                            quantity=1, raw={}, payload_hash='a'*64, job_id=capture.id))
                db.add(SalesDay(tenant_id='demo', sku_id=sku, channel='WB', account=offer.account_id,
                                day=sold_on, stock=10, units=1, revenue=0))
        db.commit()
    login(client)
    response=client.get('/v2/supply/recommendations');assert response.status_code==200,response.text
    row=next(i for i in response.json()['items'] if i['id']==sku)
    assert not row['enough'] and row['quantity'] is not None and row['quantity'] > 0, row
    assert row['days_stock'] == '0.0', row
    channels = {channel['account']: channel for channel in row['pipeline']['channels']}
    assert channels['Кабинет 1']['need'] == 0
    assert channels['Кабинет 2']['need'] > 0


def test_new_warehouse_snapshot_after_sent_shipment_does_not_subtract_sent_units_twice(client,commercial):
    sku,_=commercial;day=today();user={'id':'review','tenant_id':'demo','roles':['head']}
    with Session(app.state.engine) as db:
        product=db.get(SKU,sku);product.stock=100
        at=now()-timedelta(days=1)
        db.add(ShipmentPlan(id=str(uuid4()),tenant_id='demo',sku_id=sku,sku_version=product.version,version=1,
            channel='WB',account_label='Review account',origin_label='Own',destination_label='WB',
            planned_on=day-timedelta(days=1),planned_units=20,sent_units=20,accepted_units=0,
            accepted_final=False,cancelled=False,source_ref='Review shipping evidence',source_note='Declared physical dispatch',
            head_hash='a'*64,created_at=at,updated_at=at))
        db.flush()
        onec_stock.load(db,user,[{'warehouse':'Own','code':product.code,'name':product.name,'quantity':Decimal(80)}],
            day,source='manual',dry_run=False)
        db.commit()
    with Session(app.state.engine) as db:
        evidence=replenishment.context(db,user)[sku]
    line,product,_=projection();line['target_days']=65
    result=replenishment.project(line,product,evidence)
    # Snapshot already contains 80 = 100 - 20 dispatched. Do not invent a new
    # 10-unit purchase from subtracting that dispatch again. Unknown is safe.
    assert result['quantity']==0 or result['quantity'] is None and result['pipeline']['blockers'],result


def test_completed_shipment_after_warehouse_snapshot_still_requires_reconciliation(client,commercial):
    sku,_=commercial;day=today();user={'id':'review','tenant_id':'demo','roles':['head']}
    with Session(app.state.engine) as db:
        product=db.get(SKU,sku)
        onec_stock.load(db,user,[{'warehouse':'Own','code':product.code,'name':product.name,'quantity':Decimal(100)}],
            day-timedelta(days=1),source='manual',dry_run=False)
        at=now()
        db.add(ShipmentPlan(id=str(uuid4()),tenant_id='demo',sku_id=sku,sku_version=product.version,version=1,
            channel='WB',account_label='Review account',origin_label='Own',destination_label='WB',
            planned_on=day,planned_units=20,sent_units=20,accepted_units=20,
            accepted_final=True,cancelled=False,source_ref='Completed shipping evidence',source_note='Sent and accepted after the last physical stock report',
            head_hash='a'*64,created_at=at,updated_at=at))
        db.commit()
    with Session(app.state.engine) as db:
        evidence=replenishment.context(db,user)[sku]
    # Completing the manual plan does not update SKU.stock. Marketplace stock
    # can already include the 20 accepted units while own stock still has 100.
    assert evidence['own']['shipment_reconciliation_required'],evidence
