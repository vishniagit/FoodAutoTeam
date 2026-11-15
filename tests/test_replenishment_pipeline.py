"""Physical stock, per-channel demand, incoming timing and guarded order writes."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from test_workspace_v2 import facts
from test_procurement_parameters import supplier, body

from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.workspace_models import PurchaseOrder, Receipt
from apps.api.services.replenishment import project
from apps.api.services.marketplace_reports import today
from apps.api.supplier_sku_models import SKUProcurementParameter


def source():
    product={'id':'sku','name':'Synthetic','code':'SYNTH','version':1,'channels':{'wb':{'units':30,'stock':0,'sales_complete':True},'ozon':{'units':30,'stock':100,'sales_complete':True}}}
    line={'id':'sku','name':'Synthetic','code':'SYNTH','version':1,'lead_days':10,'target_days':10,'moq':1,'pack_size':1,
        'quantity':20,'estimate_quantity':20,'parameters_complete':True,'reason':None,'supplier_id':'supplier','units_30':60}
    evidence={'today':today(),'own':{'physical':5,'available':5,'unavailable':0,'tracked':0,'quarantined':0,'expired':0,'consistent':True,
        'reserved_shipments':0,'free':5,'over_reserved':False},'orders':[],'lots':[],'quotes':[],'shipments':[],'warehouse_as_of':None}
    return line,product,evidence


def test_own_stock_is_deducted_once_and_other_marketplace_surplus_stays_separate():
    line,product,evidence=source()
    result=project(line,product,evidence)
    assert result['quantity']==15 and result['pipeline']['gross_need']==20
    assert result['pipeline']['available_for_horizon']==5
    assert result['pipeline']['early_gap']==5


def test_late_orders_and_orders_outside_horizon_do_not_hide_shortage():
    line,product,evidence=source();day=today()
    evidence['orders']=[{'id':str(i),'status':'approved','outstanding':count,'expected_on':str(day+timedelta(days=offset)),
        'overdue':offset<0} for i,count,offset in [(1,4,1),(2,99,-1),(3,99,50)]]
    result=project(line,product,evidence)
    assert result['quantity'] is None and result['estimate_quantity']==11 and result['pipeline']['incoming']==4 and result['pipeline']['overdue']==99
    assert result['pipeline']['early_gap']==1


def test_incoming_after_stockout_keeps_early_gap_visible():
    line,product,evidence=source()
    evidence['orders']=[{'id':'later','status':'in_transit','outstanding':30,'expected_on':str(today()+timedelta(days=10)),'overdue':False}]
    result=project(line,product,evidence)
    assert result['quantity'] is None and not result['enough'] and result['pipeline']['early_gap']==4


def test_expiring_lots_and_reservations_are_not_available_for_new_horizon():
    line,product,evidence=source()
    evidence['own'].update(physical=20,available=12,free=7,reserved_shipments=5,unavailable=8,quarantined=5,expired=3,tracked=20)
    evidence['lots']=[{'id':'lot','version':1,'lot':'LOT','remaining':4,'expires_on':str(today()+timedelta(days=5)),'quarantined':False,'usable':True}]
    result=project(line,product,evidence)
    assert result['pipeline']['available_for_horizon']==7 and result['quantity']==13


def test_draft_and_inconsistent_inventory_block_actionable_quantity_but_keep_basis():
    line,product,evidence=source()
    evidence['orders']=[{'id':'draft','status':'draft','outstanding':99,'expected_on':str(today()),'overdue':False}]
    result=project(line,product,evidence)
    assert result['quantity'] is None and result['estimate_quantity']==15 and result['pipeline']['incoming']==0
    assert 'черновик' in result['reason']
    line,product,evidence=source();evidence['own']['consistent']=False
    assert project(line,product,evidence)['quantity'] is None


def test_exact_quantity_quote_and_money_redaction():
    line,product,evidence=source()
    parameter=SimpleNamespace(unit_price=Decimal('12.345678'),source_ref='Synthetic price',shelf_life_days=180)
    evidence['quotes']=[{'id':'q','supplier_id':'supplier','quantity':15,'unit_cost':'11.15','amount':'167.25','source_ref':'Synthetic quote','rate_date':str(today())}]
    priced=project(deepcopy(line),product,evidence,parameter,money_visible=True)
    assert priced['funding']['amount']=='167.25' and priced['funding']['quote_id']=='q'
    assert 'funding' not in project(deepcopy(line),product,evidence,parameter,money_visible=False)
    evidence['quotes'][0]['quantity']=16
    other=project(deepcopy(line),product,evidence,parameter,money_visible=True)
    assert other['funding']['unit_cost']=='12.35' and other['funding']['amount']=='185.25'


def configured(client):
    sku,_,_=facts(client);sid=supplier();login(client)
    response=client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid,unit_price='12.35')]})
    assert response.status_code==200,response.text
    return sku,sid


def recommendation(client,sku):
    response=client.get('/v2/supply/recommendations');assert response.status_code==200,response.text
    return next(i for i in response.json()['items'] if i['id']==sku)


def order_body(row):
    return {'idempotency_key':str(uuid4()),'items':[{'sku_id':row['id'],'sku_version':row['version'],
        'supplier_id':row['supplier_id'],'supplier_version':row['supplier_version'],'parameter_version':row['parameter_version'],
        'quantity':row['quantity'],'unit_cost':row['funding']['unit_cost'],'expected_on':row['pipeline']['expected_on'],
        'recommendation_hash':row['recommendation_hash']}]}


def test_partial_receipts_reduce_incoming_by_gross_received_and_count_remaining_stock_once(client):
    sku,sid=configured(client)
    with Session(app.state.engine) as db:
        order=PurchaseOrder(tenant_id='demo',sku_id=sku,supplier_id=sid,quantity=20,unit_cost=10,expected_on=today()+timedelta(days=5),status='approved')
        db.add(order);db.flush()
        db.add(Receipt(tenant_id='demo',order_id=order.id,received=8,defective=2,remaining=6,expires_on=today()+timedelta(days=100),lot='PARTIAL',note='Synthetic receipt'))
        db.get(SKU,sku).stock=6;db.commit()
    row=recommendation(client,sku)
    assert row['pipeline']['incoming']==12 and row['pipeline']['available_for_horizon']==6
    assert row['quantity']==30 and row['funding']['amount']=='370.50'


def test_guard_rechecks_sources_and_replay_does_not_duplicate_orders(client):
    sku,_=configured(client);row=recommendation(client,sku);payload=order_body(row)
    assert client.post('/v2/supply/orders/preview',json=payload).status_code==200
    with Session(app.state.engine) as db:db.get(SKU,sku).stock=1;db.commit()
    assert client.post('/v2/supply/orders',json=payload).status_code==409
    fresh=recommendation(client,sku);payload=order_body(fresh)
    created=client.post('/v2/supply/orders',json=payload)
    assert created.status_code==201,created.text
    assert client.post('/v2/supply/orders',json=payload).json()['unchanged']
    duplicate={**payload,'idempotency_key':str(uuid4())}
    assert client.post('/v2/supply/orders',json=duplicate).status_code==409
    blocked=recommendation(client,sku)
    assert blocked['quantity'] is None and 'черновик' in blocked['reason']
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.sku_id==sku))==1


def test_logistician_sees_quantities_without_procurement_money(client):
    sku,_=configured(client);login(client,'logistician')
    row=recommendation(client,sku)
    assert 'pipeline' in row and 'funding' not in row
    assert all('payments' not in o for o in row['pipeline']['orders'])


def test_fresh_complete_sources_are_required_for_actionable_recommendation(client):
    from apps.api.marketplace_work_models import MarketplaceFact
    sku,_=configured(client)
    with Session(app.state.engine) as db:
        for fact in db.scalars(select(MarketplaceFact).where(MarketplaceFact.kind=='stocks')):fact.updated_at=now()-timedelta(days=3)
        db.commit()
    row=recommendation(client,sku)
    assert row['quantity'] is None


def test_planned_quantity_cannot_bypass_shelf_life_by_manual_override(client):
    sku,_=configured(client);row=recommendation(client,sku);payload=order_body(row)
    payload['items'][0]['quantity']=100000
    response=client.post('/v2/supply/orders/preview',json=payload)
    assert response.status_code==422 and 'годности' in response.text


def test_one_fresh_warehouse_row_does_not_hide_another_stale_row(client):
    from apps.api.marketplace_work_models import MarketplaceFact
    sku,_=configured(client)
    with Session(app.state.engine) as db:
        stock=db.scalar(select(MarketplaceFact).where(MarketplaceFact.kind=='stocks',MarketplaceFact.category=='quantity'))
        db.add(MarketplaceFact(tenant_id=stock.tenant_id,account_id=stock.account_id,kind='stocks',source_id='stale-other-warehouse',
            external_sku=stock.external_sku,day=stock.day,category='quantity',amount=None,quantity=100,warehouse='Old warehouse',
            raw={},payload_hash='f'*64,job_id=stock.job_id,updated_at=now()-timedelta(days=3)))
        db.commit()
    row=recommendation(client,sku)
    assert row['quantity'] is None and row['pipeline']['blockers']


def test_current_payment_schedule_reports_remaining_after_partial_payment(client):
    sku,sid=configured(client)
    with Session(app.state.engine) as db:
        order=PurchaseOrder(tenant_id='demo',sku_id=sku,supplier_id=sid,quantity=10,unit_cost=Decimal('10.01'),
            expected_on=today()+timedelta(days=3),status='approved',approved_by='synthetic');db.add(order);db.commit();identity=order.id
    basic={'version':0,'order_version':1,'idempotency_key':str(uuid4()),'source_ref':'Synthetic agreement','source_note':'Synthetic payment terms'}
    terms={**basic,'stages':[{'stage_id':'advance','label':'Аванс','due_on':str(today()),'amount':'100.10'}]}
    response=client.put('/order-payments/orders/'+identity+'/terms',json=terms);assert response.status_code==200,response.text
    response=client.post('/order-payments/orders/'+identity+'/confirm',json={**basic,'version':1,'idempotency_key':str(uuid4())});assert response.status_code==200,response.text
    response=client.post('/order-payments/orders/'+identity+'/payments',json={**basic,'version':2,'idempotency_key':str(uuid4()),'stage_id':'advance','amount':'30.05','paid_on':str(today())});assert response.status_code==200,response.text
    row=recommendation(client,sku)
    assert row['funding']['unpaid']=='70.05' and row['funding']['unplanned_orders']==0
    with Session(app.state.engine) as db:db.get(PurchaseOrder,identity).version+=1;db.commit()
    stale=recommendation(client,sku)
    assert stale['funding']['unpaid']=='0.00' and stale['funding']['unplanned_orders']==1
