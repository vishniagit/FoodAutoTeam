from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import SKU, Task, now
from apps.api.workspace_models import Supplier, PurchaseOrder, Receipt, ProductPolicy, SalesDay
from apps.api.services.inventory import stock_summary
from test_api import client, login


def test_available_stock_no_double_subtraction_and_tenant(client):
    login(client)
    with Session(client.app.state.engine) as db:
        sku = db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        sku.stock=20
        supplier=Supplier(tenant_id='demo',name='Stock test',country='RU',language='ru',lead_days=7,moq=1,pack_size=1);db.add(supplier);db.flush()
        order=PurchaseOrder(tenant_id='demo',supplier_id=supplier.id,sku_id=sku.id,quantity=20,unit_cost=1,expected_on=now().date(),status='received');db.add(order);db.flush()
        db.add_all([Receipt(tenant_id='demo',order_id=order.id,received=5,remaining=5,defective=0,expires_on=now().date(),lot='both',note='',quarantined=True),Receipt(tenant_id='other',order_id=order.id,received=99,remaining=99,defective=0,expires_on=now().date(),lot='foreign',note='',quarantined=True)])
        db.flush()
        result=stock_summary(db,'demo',sku)
        assert result['available']==15 and result['unavailable']==5
        assert result['quarantined']==5 and result['expired']==5 and result['consistent']
        sku.stock=2
        result=stock_summary(db,'demo',sku)
        assert result['available']==0 and not result['consistent']
        db.rollback()


def test_template_business_deadline_and_frozen_calendar(client):
    login(client)
    config={'version':0,'timezone':'UTC','workweek':[0,1,2,3,4],'start_minute':540,'end_minute':1020,'overrides':[{'date':'2026-10-12','working':False,'reason':'Team break'}]}
    assert client.put('/business-calendar',json=config).status_code==200
    friday=datetime(2026,10,9,16,0,tzinfo=timezone.utc)
    with patch('apps.api.domains.task_types.now',return_value=friday):
        result=client.post('/task-types/stock_low/create',json={'business_minutes':120})
    assert result.status_code==201,result.text
    row=result.json()
    assert datetime.fromisoformat(row['due_at']).replace(tzinfo=timezone.utc)==datetime(2026,10,13,10,0,tzinfo=timezone.utc)
    assert row['sla_snapshot']['calendar']['version']==1
    assert row['sla_snapshot']['work_minutes']==120
    config['version']=1;config['overrides']=[]
    assert client.put('/business-calendar',json=config).status_code==200
    reread=next(t for t in client.get('/task-types/tasks').json() if t['id']==row['id'])
    assert reread['due_at']==row['due_at'] and reread['sla_snapshot']==row['sla_snapshot']
    assert client.post('/task-types/stock_low/create',json={'business_minutes':1,'due_minutes':1}).status_code==422


def test_planning_uses_available_stock_but_physical_shelf_cap(client):
    login(client)
    with Session(client.app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));sku.stock=20
        supplier=Supplier(tenant_id='demo',name='Planning supplier',country='RU',language='ru',lead_days=7,moq=1,pack_size=1);db.add(supplier);db.flush()
        order=PurchaseOrder(tenant_id='demo',sku_id=sku.id,supplier_id=supplier.id,quantity=10,unit_cost=1,expected_on=now().date(),status='received');db.add(order);db.flush()
        db.add(Receipt(tenant_id='demo',order_id=order.id,received=10,remaining=10,defective=0,lot='quarantine',note='',quarantined=True,expires_on=now().date()+timedelta(days=20)))
        policy=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='demo',ProductPolicy.sku_id==sku.id))
        if not policy:
            policy=ProductPolicy(tenant_id='demo',sku_id=sku.id,price_floor=1,price_ceiling=1000);db.add(policy)
        policy.shelf_life_days=100;policy.safety_days=0
        from procurement_fixtures import register
        register(db,'demo',sku.id,supplier.id,lead=7,moq=1,pack=1,safety=0,shelf=100)
        for i in range(30):db.add(SalesDay(tenant_id='demo',sku_id=sku.id,day=now().date()-timedelta(days=i),channel='WB',account='test',units=3,stock=20,revenue=3,ad_spend=0,clicks=0))
        db.commit();ids=sku.id,supplier.id
    result=client.post('/planning/preview',json={'sku_id':ids[0],'supplier_id':ids[1]})
    assert result.status_code==200,result.text
    data=result.json()
    assert data['stock']==20 and data['available_stock']==10
    assert data['recommendation']['quantity']==11
    assert data['shelf_capacity']=='130.00'
    old=client.get('/procurement/recommendation',params={'sku_id':ids[0],'supplier_id':ids[1]}).json()
    assert old['available_stock']==10 and old['quantity']==11
