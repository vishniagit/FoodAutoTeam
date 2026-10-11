from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func, event
from sqlalchemy.orm import Session
from apps.api.models import Base, SKU, Audit, Task
from apps.api.workspace_models import Supplier, PurchaseOrder, SalesDay, Receipt, OutboxEvent
from apps.api.calendar_models import BusinessCalendar
from apps.api.supply_risk_models import SupplyRiskEvidence
from apps.api.services import supply_risk_runtime as service
from apps.api.domains.supply_risk import router, RecordInput
from apps.api.domains.supply import router as supply_router
from apps.api.security import actor

AT = datetime(2030, 1, 1, 10, tzinfo=timezone.utc)
TODAY = AT.date()
USER = {'id':'actor', 'tenant_id':'one', 'roles':['buyer']}


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(service, 'now', lambda: AT)
    engine = create_engine('sqlite:///'+str(tmp_path/'risk.db'))
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant in ('one', 'two'):
            db.add(SKU(id=tenant, tenant_id=tenant, code='SKU-'+tenant, name='Synthetic SKU', category='food', price=Decimal('12345.67'), cost=Decimal('9876.54'), stock=5, status='active'))
            db.add(Supplier(id=tenant, tenant_id=tenant, name='Supplier '+tenant, country='RU', language='Russian', status='active', lead_days=14, moq=1, pack_size=1))
            db.add(PurchaseOrder(id=tenant, tenant_id=tenant, supplier_id=tenant, sku_id=tenant, quantity=20, unit_cost=Decimal('8765.43'), expected_on=TODAY, status='approved', note=''))
            for offset in range(1, 15):
                db.add(SalesDay(tenant_id=tenant, sku_id=tenant, day=TODAY-timedelta(days=offset), channel='WB', account='manual-label', units=5, stock=1, revenue=Decimal('12345.67'), ad_spend=Decimal('999.99')))
        db.commit()
    yield engine
    engine.dispose()


def preview(db, **changes):
    return service.calculate(db, USER, 'one', changes.get('expected_on', TODAY+timedelta(days=2)), changes.get('horizon_days',4), changes.get('version',1))


def body(value):
    return RecordInput(version=value['order_version'], expected_on=value['expected_on'], horizon_days=value['horizon_days'], preview_hash=value['preview_hash'], business_date=value['business_date'])


def test_readonly_calculation_uses_current_daily_sources_without_private_finance(source):
    with Session(source) as db:
        value = preview(db)
        assert value['state']=='shortage_risk'
        assert value['result']['additional_unmet_units']=='5.000000'
        assert value['result']['demand_basis']=='current_calculated_seasonal_daily'
        encoded=json.dumps(value)
        for private in ('9876.54','8765.43','12345.67','999.99','manual-label','"unit_cost"','"revenue"'):
            assert private not in encoded
        assert db.scalar(select(func.count()).select_from(SupplyRiskEvidence))==0
        assert db.scalar(select(func.count()).select_from(Audit))==0
        assert value['external_writes']==0


def test_record_recomputes_exact_snapshot_and_replay_dedups_without_additional_audit(source):
    with Session(source) as db:
        value=preview(db); row, unchanged=service.record(db, USER, 'one', body(value)); db.commit()
        assert not unchanged
        again, unchanged=service.record(db, USER, 'one', body(value)); db.commit()
        assert unchanged and row.id==again.id
        assert db.scalar(select(func.count()).select_from(SupplyRiskEvidence))==1
        assert db.scalar(select(func.count()).select_from(Audit))==1
        assert service.present(db,USER,row)['current_sources'] is True


@pytest.mark.parametrize('change', ['stock','sales','calendar','incoming','order_version','day'])
def test_record_refuses_changed_sources_or_calendar_day_without_proof(source,monkeypatch,change):
    with Session(source) as db:
        value=preview(db)
        if change=='stock': db.get(SKU,'one').stock=6
        elif change=='sales': db.scalar(select(SalesDay).where(SalesDay.tenant_id=='one')).units=8
        elif change=='calendar': db.add(BusinessCalendar(tenant_id='one',timezone='UTC'))
        elif change=='incoming': db.add(PurchaseOrder(tenant_id='one',supplier_id='one',sku_id='one',quantity=10,unit_cost=1,expected_on=TODAY+timedelta(days=1),status='approved',note=''))
        elif change=='order_version': db.get(PurchaseOrder,'one').version=2
        elif change=='day': monkeypatch.setattr(service,'now',lambda: AT+timedelta(days=1))
        db.commit()
        with pytest.raises(HTTPException) as error: service.record(db,USER,'one',body(value))
        assert error.value.status_code==409
        db.rollback()
        assert db.scalar(select(func.count()).select_from(SupplyRiskEvidence))==0


def test_partial_receipt_reduces_incoming_by_gross_received_not_remaining_stock(source):
    with Session(source) as db:
        db.add(Receipt(tenant_id='one',order_id='one',received=10,defective=2,remaining=0,expires_on=TODAY+timedelta(days=100),lot='lot',note=''))
        db.commit(); value=preview(db)
        assert value['order']['remaining_units']==10
        assert value['result']['same_order_rows_excluded']==1
        assert sum(Decimal(row['incoming_units']) for row in value['result']['delayed']['days'])==10


def test_local_business_date_controls_expired_lot_exclusion(source, monkeypatch):
    monkeypatch.setattr(service,'now',lambda: datetime(2029,12,31,22,tzinfo=timezone.utc))
    with Session(source) as db:
        db.add(Receipt(tenant_id='one',order_id='one',received=5,defective=0,remaining=5,expires_on=TODAY,lot='expired-local',note=''))
        db.commit(); value=preview(db)
        assert value['business_date']=='2030-01-01'
        assert value['source_snapshot']['inventory']['available']=='0'
        assert value['source_snapshot']['inventory']['unavailable']==5


def test_no_training_is_insufficient_and_never_filled_with_zero_demand(source):
    with Session(source) as db:
        for row in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one')): db.delete(row)
        db.commit(); value=preview(db)
        assert value['state']=='insufficient_data'
        assert 'unreliable_demand_basis' in value['result']['reasons']
        assert value['result']['delayed'] is None
        proof,_=service.record(db,USER,'one',body(value));db.commit()
        assert proof.state=='insufficient_data'


def test_incoming_cap_blocks_projection_without_silent_truncation(source):
    with Session(source) as db:
        db.add_all([PurchaseOrder(id='incoming-'+str(i),tenant_id='one',supplier_id='one',sku_id='one',quantity=1,unit_cost=1,expected_on=TODAY+timedelta(days=1),status='approved',note='') for i in range(500)])
        db.commit(); value=preview(db)
        assert value['state']=='insufficient_data'
        assert 'incoming_source_limit_exceeded' in value['result']['reasons']
        assert value['source_snapshot']['incoming_truncated'] is True
        assert value['source_snapshot']['incoming_source_count_scanned']==501
        assert value['result']['delayed'] is None


def test_receipt_cap_reports_unknown_actual_values(source,monkeypatch):
    monkeypatch.setattr(service,'MAX_RECEIPTS',1)
    with Session(source) as db:
        for i in range(2):db.add(Receipt(tenant_id='one',order_id='one',received=1,defective=0,remaining=1,expires_on=TODAY+timedelta(days=10),lot=str(i),note=''))
        db.commit();value=preview(db)
        assert value['state']=='insufficient_data'
        assert value['source_snapshot']['inventory']['available'] is None
        assert value['order']['remaining_units'] is None
        assert value['source_snapshot']['order']['remaining_units'] is None
        assert value['result']['delayed'] is None


def test_overdue_confirmed_incoming_is_not_invented_current_stock(source):
    with Session(source) as db:
        db.add(PurchaseOrder(tenant_id='one',supplier_id='one',sku_id='one',quantity=10,unit_cost=1,expected_on=TODAY-timedelta(days=1),status='approved',note=''))
        db.commit();value=preview(db)
        assert 'confirmed_incoming_before_projection' in value['result']['reasons']
        assert value['state']=='insufficient_data'


def test_projection_read_sql_does_not_select_financial_columns(source):
    statements=[]
    def capture(_, __, statement, ___, ____, _____): statements.append(statement)
    event.listen(source,'before_cursor_execute',capture)
    try:
        with Session(source) as db: preview(db)
    finally: event.remove(source,'before_cursor_execute',capture)
    for statement in statements:
        if statement.startswith('SELECT'):
            assert 'skus.cost' not in statement and 'purchase_orders.unit_cost' not in statement
            assert 'sales_days.revenue' not in statement and 'sales_days.ad_spend' not in statement


@pytest.fixture
def client(source):
    app=FastAPI();app.state.engine=source;app.include_router(router);app.include_router(supply_router)
    app.dependency_overrides[actor]=lambda:USER
    with TestClient(app) as client:yield client,app


def test_api_tenant_rights_history_and_source_cas(client):
    client,app=client
    assert client.get('/supply-risk/orders').status_code==200
    assert len(client.get('/supply-risk/orders').json()['items'])==1
    data={'version':1,'expected_on':'2030-01-03','horizon_days':4}
    assert client.post('/supply-risk/two/preview',json=data).status_code==404
    value=client.post('/supply-risk/one/preview',json=data).json()
    record={**data,'preview_hash':value['preview_hash'],'business_date':value['business_date']}
    app.dependency_overrides[actor]=lambda:{**USER,'roles':['finance']}
    assert client.post('/supply-risk/one/preview',json=data).status_code==200
    assert client.post('/supply-risk/one/record',json=record).status_code==403
    app.dependency_overrides[actor]=lambda:USER
    saved=client.post('/supply-risk/one/record',json=record)
    assert saved.status_code==201
    assert client.get('/supply-risk/one/history').json()['items'][0]['id']==saved.json()['id']
    app.dependency_overrides[actor]=lambda:{**USER,'tenant_id':'two'}
    assert client.get('/supply-risk/evidence/'+saved.json()['id']).status_code==404
    app.dependency_overrides[actor]=lambda:{**USER,'roles':['designer']}
    assert client.post('/supply-risk/one/preview',json=data).status_code==403


def test_reschedule_atomically_records_current_new_order_version(client,source):
    client,_=client
    response=client.patch('/purchase-orders/one',json={'version':1,'action':'reschedule','expected_on':'2030-01-03','note':'Synthetic delay'})
    assert response.status_code==200,response.text
    assert response.json()['version']==2
    with Session(source) as db:
        row=db.scalar(select(SupplyRiskEvidence))
        assert row.order_version==2 and row.origin=='reschedule'
        assert row.previous_on==TODAY and row.expected_on==TODAY+timedelta(days=2)
        assert service.present(db,USER,row)['current_sources'] is True
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='supply_delayed'))==1
        assert db.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.event_type=='supply.delayed'))==1


def test_unexpected_risk_failure_rolls_back_order_tasks_and_event(client,source,monkeypatch):
    client,_=client
    def fail(*_):raise HTTPException(409,'Synthetic source conflict')
    monkeypatch.setattr(service,'auto_reschedule',fail)
    assert client.patch('/purchase-orders/one',json={'version':1,'action':'reschedule','expected_on':'2030-01-03','note':'Synthetic delay'}).status_code==409
    with Session(source) as db:
        assert db.get(PurchaseOrder,'one').version==1 and db.get(PurchaseOrder,'one').expected_on==TODAY
        assert db.scalar(select(func.count()).select_from(SupplyRiskEvidence))==0
        assert db.scalar(select(func.count()).select_from(Task))==0
        assert db.scalar(select(func.count()).select_from(OutboxEvent))==0


def test_orm_evidence_is_immutable(source):
    with Session(source) as db:
        value=preview(db);row,_=service.record(db,USER,'one',body(value));db.commit()
        row.state='tampered'
        with pytest.raises(ValueError,match='append-only'):db.flush()
        db.rollback(); row=db.get(SupplyRiskEvidence,row.id);db.delete(row)
        with pytest.raises(ValueError,match='append-only'):db.flush()


def test_concurrent_record_same_sources_is_one_proof_and_audit(source):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    with Session(source) as db: frozen=body(preview(db))
    barrier=Barrier(2)
    def record():
        barrier.wait(timeout=5)
        with Session(source) as db:
            row,unchanged=service.record(db,USER,'one',frozen);db.commit()
            return row.id,unchanged
    with ThreadPoolExecutor(max_workers=2) as executor:
        results=list(executor.map(lambda _:record(),range(2)))
    assert results[0][0]==results[1][0]
    assert sorted(value[1] for value in results)==[False,True]
    with Session(source) as db:
        assert db.scalar(select(func.count()).select_from(SupplyRiskEvidence))==1
        assert db.scalar(select(func.count()).select_from(Audit))==1


def test_rollover_during_record_rolls_back_pending_evidence_and_audit(source,monkeypatch):
    with Session(source) as db:
        value=preview(db)
        original=service.save
        def save(*args):
            result=original(*args)
            monkeypatch.setattr(service,'now',lambda:AT+timedelta(days=1))
            return result
        monkeypatch.setattr(service,'save',save)
        with pytest.raises(HTTPException) as error:service.record(db,USER,'one',body(value))
        assert error.value.status_code==409
        db.rollback()
        assert db.scalar(select(func.count()).select_from(SupplyRiskEvidence))==0
        assert db.scalar(select(func.count()).select_from(Audit))==0


def test_calculated_daily_overflow_and_legacy_dates_are_insufficient_not_500(source,monkeypatch):
    original=service.seasonal_forecast.forecast
    def overflow(*args):
        result=original(*args)
        result['daily_forecast'][0]['units']='10000000.000001'
        return result
    monkeypatch.setattr(service.seasonal_forecast,'forecast',overflow)
    with Session(source) as db:
        value=preview(db)
        assert value['state']=='insufficient_data'
        assert 'forecast_demand_limit_exceeded' in value['result']['reasons']
        assert value['result']['delayed'] is None
    monkeypatch.setattr(service.seasonal_forecast,'forecast',original)
    with Session(source) as db:
        db.get(PurchaseOrder,'one').expected_on=date(1900,1,1);db.commit()
        value=preview(db)
        assert 'unsupported_source_date' in value['result']['reasons']
        assert value['previous_on']=='1900-01-01'
        assert value['state']=='insufficient_data'


def test_existing_reschedule_outside_supported_date_records_insufficient_instead_of_rejecting(client):
    client,_=client
    response=client.patch('/purchase-orders/one',json={'version':1,'action':'reschedule','expected_on':'2200-01-01','note':'Legacy long schedule'})
    assert response.status_code==200,response.text
    assert response.json()['supply_risk']['state']=='insufficient_data'
    explicit=client.post('/supply-risk/one/preview',json={'version':2,'expected_on':'2201-01-01'})
    assert explicit.status_code==422


def test_unsupported_other_arrival_preserves_source_date_and_blocks_projection(source):
    with Session(source) as db:
        db.add(PurchaseOrder(tenant_id='one',supplier_id='one',sku_id='one',quantity=10,unit_cost=1,expected_on=date(2200,1,1),status='approved',note=''))
        db.commit();value=preview(db)
        assert value['state']=='insufficient_data'
        assert 'unsupported_source_date' in value['result']['reasons']
        assert any(row['expected_on']=='2200-01-01' for row in value['source_snapshot']['incoming'])


def test_orders_exact_search_and_foreign_parent_chain_excluded(client,source):
    client,_=client
    with Session(source) as db:
        db.add(PurchaseOrder(id='bad-chain',tenant_id='one',supplier_id='two',sku_id='two',quantity=1,unit_cost=1,expected_on=TODAY,status='approved',note=''))
        db.commit()
    assert [row['id'] for row in client.get('/supply-risk/orders?q=one').json()['items']]==['one']
    assert client.get('/supply-risk/orders?q=bad-chain').json()['items']==[]
    assert client.get('/supply-risk/orders?q=%25').json()['items']==[]


@pytest.mark.parametrize('changes', [{'version':True},{'horizon_days':85},{'horizon_days':1.0},{'unexpected':1}])
def test_strict_cas_horizon_and_body_contract(client,changes):
    client,_=client
    response=client.post('/supply-risk/one/preview',json={'version':1,'expected_on':'2030-01-03',**changes})
    assert response.status_code==422


def test_bounded_history_cursor_scope_and_no_implicit_detail_read(client,source):
    client,app=client
    with Session(source) as db:
        for i in range(27):
            db.add(SupplyRiskEvidence(id='history-'+str(i),tenant_id='one',order_id='one',sku_id='one',order_version=1,business_date=TODAY,
                previous_on=TODAY,expected_on=TODAY+timedelta(days=2),horizon_days=4,source_hash=format(i,'064x'),preview_hash='b'*64,
                source_snapshot={'private_marker':'must not serialize in list'},result={},state='insufficient_data',origin='manual',actor='actor'))
        db.commit()
    first=client.get('/supply-risk/one/history?limit=25').json()
    assert len(first['items'])==25 and first['has_more']
    assert 'source_snapshot' not in first['items'][0] and 'result' not in first['items'][0]
    second=client.get('/supply-risk/one/history',params={'limit':25,'cursor':first['next_cursor']}).json()
    assert len(second['items'])==2 and second['has_more'] is False
    assert not ({row['id'] for row in first['items']} & {row['id'] for row in second['items']})
    app.dependency_overrides[actor]=lambda:{**USER,'id':'new-actor'}
    assert client.get('/supply-risk/one/history',params={'cursor':first['next_cursor']}).status_code==422
