from datetime import date,datetime,timedelta,timezone
from sqlalchemy.orm import Session
from apps.api.domains import planning as domain
from apps.api.workspace_models import PurchaseOrder,Receipt,SalesDay
from test_planning import planning,BODY


def test_seasonal_available_stock_excludes_lot_expired_on_local_business_date(planning,monkeypatch):
    client,engine,_=planning
    monkeypatch.setattr(domain,'now',lambda:datetime(2026,12,31,22,tzinfo=timezone.utc))
    with Session(engine) as db:
        db.add(PurchaseOrder(id='received',tenant_id='one',sku_id='one',supplier_id='supplier-one',quantity=5,unit_cost=1,expected_on=date(2026,12,30),status='received'))
        db.add(Receipt(tenant_id='one',order_id='received',received=5,defective=0,remaining=5,expires_on=date(2027,1,1),lot='local-expiry',note=''))
        for offset in range(1,57):
            db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='manual',day=date(2027,1,1)-timedelta(days=offset),units=10,stock=1,revenue=0))
        db.commit()
    result=client.post('/planning/preview',json={**BODY,'forecast_mode':'seasonal'}).json()
    assert result['as_of']=='2027-01-01'
    assert result['stock_balance']['physical']==5 and result['stock_balance']['expired']==5
    assert result['available_stock']==0 and result['stock_balance']['consistent']
    assert result['forecast']['procurement_basis']['demand_units']=='140.000000'
    assert result['recommendation']['quantity']==140
