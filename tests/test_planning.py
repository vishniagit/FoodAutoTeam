from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.domains.planning import router, aggregate, backtest
from apps.api.models import Base, SKU, now
from apps.api.security import ROLES, actor
from apps.api.workspace_models import ProductPolicy, PurchaseOrder, Receipt, SalesDay, Supplier
from procurement_fixtures import register


@pytest.fixture
def planning():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = FastAPI(); app.state.engine = engine; app.include_router(router)
    identity = {'id': 'local:test', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: identity
    with Session(engine) as db:
        for tenant in ['one', 'two']:
            db.add(SKU(id=tenant, tenant_id=tenant, code='SKU', name='Product', category='food', stock=5, price=999, cost=444))
            db.add(Supplier(id='supplier-'+tenant, tenant_id=tenant, name='Supplier', country='RU', language='ru', lead_days=7, moq=10, pack_size=5))
            db.add(ProductPolicy(tenant_id=tenant, sku_id=tenant, price_floor=100, price_ceiling=200, safety_days=7, shelf_life_days=180))
            register(db,tenant,tenant,'supplier-'+tenant)
        db.commit()
    with TestClient(app) as client:
        yield client, engine, identity
    engine.dispose()


def sales(engine, values, tenant='one', channel='WB', offset=0, stock=10):
    with Session(engine) as db:
        for i, units in enumerate(values):
            db.add(SalesDay(tenant_id=tenant, sku_id=tenant, channel=channel, account='local', day=now().date()-timedelta(days=len(values)-1-i+offset), units=units, stock=stock, revenue=Decimal('100.00')))
        db.commit()


BODY = {'sku_id':'one', 'supplier_id':'supplier-one'}


@pytest.mark.parametrize('role', list(ROLES))
def test_planning_roles_and_no_financial_fields(planning, role):
    c, engine, identity = planning; identity['roles']=[role]
    allowed = role in {'head','admin','buyer','logistician','finance'}
    response = c.post('/planning/preview',json=BODY)
    assert response.status_code == (200 if allowed else 403)
    assert c.get('/planning/options').status_code == (200 if allowed else 403)
    if allowed:
        assert 'price' not in response.text and 'cost' not in response.text and 'revenue' not in response.text


def test_planning_exact_decimal_and_read_only_transit(planning):
    c, engine, _ = planning
    sales(engine,[3]*30)
    with Session(engine) as db:
        order=PurchaseOrder(id='order',tenant_id='one',supplier_id='supplier-one',sku_id='one',quantity=20,unit_cost=10,expected_on=now().date(),status='in_transit')
        db.add(order);db.add(Receipt(tenant_id='one',order_id='order',received=8,defective=1,expires_on=now().date()+timedelta(days=100),lot='l',note=''))
        db.commit()
        counts = {t.name: db.scalar(select(func.count()).select_from(t)) for t in Base.metadata.sorted_tables}
    data=c.post('/planning/preview',json={**BODY,'season':'1.125'}).json()
    assert data['forecast']['daily']=='3.38'
    assert data['forecast']['baseline_daily']=='3.00'
    assert data['in_transit']==12 and data['shelf_capacity']=='287.20'
    assert data['recommendation']['quantity']==35
    assert data['read_only'] is True
    assert data['backtest']['mae']=='0.00' and data['backtest']['mape_pct']=='0.00'
    with Session(engine) as db:
        assert counts == {t.name: db.scalar(select(func.count()).select_from(t)) for t in Base.metadata.sorted_tables}
        assert db.get(SKU,'one').stock==5 and db.get(PurchaseOrder,'order').quantity==20


def test_planning_stockout_missing_days_future_and_tenant(planning):
    c, engine, _ = planning
    sales(engine,[2]*15)
    sales(engine,[999]*15,tenant='two')
    sales(engine,[50],channel='Ozon',stock=0)
    with Session(engine) as db:
        db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='future',day=now().date()+timedelta(days=1),units=10000,stock=1,revenue=0))
        db.commit()
    data=c.post('/planning/preview',json=BODY).json()
    assert data['forecast']['daily']=='2.00' and data['forecast']['observed_days']==14
    assert data['excluded_stockout_days']==1 and data['history_days']==15
    assert data['history'][-1]['included'] is False
    assert c.post('/planning/preview',json={**BODY,'sku_id':'two'}).status_code==404
    assert c.post('/planning/preview',json={**BODY,'supplier_id':'supplier-two'}).status_code==404


def test_planning_manual_reason_and_safety_bounds(planning):
    c, engine, _ = planning
    assert c.post('/planning/preview',json={**BODY,'manual_daily':'12.25'}).status_code==422
    for key,value in [('season','NaN'),('season','5.001'),('pack_size',0),('moq',1000001),('lead_days',366),('in_transit',-1)]:
        assert c.post('/planning/preview',json={**BODY,key:value}).status_code==422
    data=c.post('/planning/preview',json={**BODY,'manual_daily':'12.25','correction_reason':'Demand correction'}).json()
    assert data['forecast']['manual'] is True and data['forecast']['daily']=='12.25'
    assert data['recommendation']['blocked'] is True  # No invented history.
    sales(engine,[2]*14)
    data=c.post('/planning/preview',json={**BODY,'manual_daily':'12.25','correction_reason':'Demand correction','in_transit':0,'moq':1000000}).json()
    assert data['recommendation']['blocked'] is True and data['shelf_capacity']=='1097.50'
    with Session(engine) as db:
        supplier=db.get(Supplier,'supplier-one');supplier.status='blocked';db.commit()
    assert c.post('/planning/preview',json=BODY).json()['recommendation']['blocked'] is True


def test_backtest_chronology_zero_actual_denominator_and_missing_dates():
    from types import SimpleNamespace
    start=now().date()-timedelta(days=90)
    days=[SimpleNamespace(day=start+timedelta(days=i*2),units=10 if i<14 else 0,stock=1) for i in range(28)]
    result=backtest(days)
    assert result['sample_count']==14 and result['mape_sample_count']==0 and result['mape_pct'] is None
    assert result['rows'][0]['predicted']=='10.00' # Future zero observations excluded.
    assert len(result['rows'])==14 and result['rows'][1]['predicted']!='0.00'
    assert backtest(days[:27])['available'] is False
    assert len(aggregate(days))==28 # Missing dates not synthesized.


def test_backtest_rejects_sparse_recent_training_window():
    from types import SimpleNamespace
    start=now().date()-timedelta(days=120)
    days=[SimpleNamespace(day=start+timedelta(days=i),units=10,stock=1 if i<14 or i>=90 else 0) for i in range(104)]
    result=backtest(days)
    assert result['available'] is False and result['sample_count']==0


def test_planning_manual_supplier_parameters_missing_policy_and_transit_override(planning):
    c, engine, _ = planning
    sales(engine,[10]*28)
    manual={'sku_id':'one','lead_days':3,'moq':5,'pack_size':6,'in_transit':100}
    assert c.post('/planning/preview',json={'sku_id':'one'}).status_code==422
    response=c.post('/planning/preview',json=manual)
    assert response.status_code==200
    data=response.json()
    assert data['in_transit']==100 and data['actual_in_transit']==0
    assert data['recommendation']['quantity']==0 and data['recommendation']['blocked'] is False
    with Session(engine) as db:
        row=db.scalar(select(ProductPolicy).where(ProductPolicy.sku_id=='one'));db.delete(row);db.commit()
    data=c.post('/planning/preview',json=manual).json()
    assert data['shelf_capacity'] is None and data['recommendation']['blocked'] is True
