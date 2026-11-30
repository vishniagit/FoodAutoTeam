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
