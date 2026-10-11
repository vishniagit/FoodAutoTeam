from datetime import date
from decimal import Decimal
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.allocation_models import LotChargeAllocation
from apps.api.cost_models import LotCost
from apps.api.domains import lot_allocations
from apps.api.models import Base, SKU, Audit, now
from apps.api.workspace_models import FinanceLine, OutboxEvent, PurchaseOrder, Receipt, Supplier
from apps.api.security import actor
from apps.api.services import lot_allocations as service


def bases():
    return [{'receipt_id':identity,'received':1,'defective':0,'unit_purchase_cost':'10.00'} for identity in ['c','a','b']]


def charge(amount='0.02',method='quantity',identity='freight'):
    return {'charge_id':identity,'kind':'freight','amount':amount,'source_ref':'Manual invoice','method':method}


def test_each_charge_largest_remainder_tie_and_unit_conservation():
    result=service.calculate(bases(),[charge(),charge('0.01',identity='duty')])
    by_id={row['charge_id']:row for row in result['charges']}
    assert [row['amount'] for row in by_id['freight']['shares']]==['0.01','0.01','0.00']
    assert [row['amount'] for row in by_id['duty']['shares']]==['0.01','0.00','0.00']
    assert result['totals']['additional_cost']=='0.03'
    for row in result['charges']:
        assert sum(Decimal(item['amount']) for item in row['shares'])==Decimal(row['amount'])
    for lot in result['lots']:
        allocation=lot['unit_calculation']['allocation']
        assert Decimal(allocation['unit_cost_floor'])*allocation['units_at_floor']+Decimal(allocation['unit_cost_plus_cent'])*allocation['units_at_plus_cent']==Decimal(lot['total_cost'])
    assert service.calculate(list(reversed(bases())),[charge('0.01',identity='duty'),charge()])==result


def test_purchase_value_and_zero_weight_without_fallback():
    rows=bases()[:2];rows[0]['unit_purchase_cost']='0.00';rows[1]['unit_purchase_cost']='10.00'
    result=service.calculate(rows,[charge('1.01',method='purchase_value')])
    allocated={row['receipt_id']:row['amount'] for row in result['charges'][0]['shares']}
    assert allocated=={'a':'1.01','c':'0.00'}
    rows[1]['unit_purchase_cost']='0'
    with pytest.raises(HTTPException,match='Нулевая'):service.calculate(rows,[charge('0',method='purchase_value')])


def test_manual_declared_weight_exact_and_missing_source():
    rows=bases()[:2]
    for row,weight in zip(rows,['0.100001','0.200002'],strict=True):row.update(weight_kg=weight,weight_source_ref='Manual weight document')
    result=service.calculate(rows,[charge('0.02',method='manual_weight')])
    allocated={row['receipt_id']:row['amount'] for row in result['charges'][0]['shares']}
    assert allocated=={'a':'0.01','c':'0.01'}
    assert result['charges'][0]['basis_total']=='300003'
    rows[0]['weight_source_ref']=''
    with pytest.raises(HTTPException):service.calculate(rows,[charge(method='manual_weight')])


@pytest.mark.parametrize('bad',[float('nan'),float('inf'),0.1,Decimal('NaN'),Decimal('Infinity'),Decimal('-1'),Decimal('0.001'),Decimal('10000000000000000')])
def test_invalid_exact_amounts(bad):
    with pytest.raises(HTTPException):service.calculate(bases(),[charge(bad)])


def test_large_integer_basis_and_grand_total_overflow():
    rows=bases()[:2]
    for row in rows:row['received']=10000000;row['unit_purchase_cost']='0.01'
    result=service.calculate(rows,[charge('9999999999799999.99')])
    assert result['totals']['total_cost']=='9999999999999999.99'
    assert sum(Decimal(row['amount']) for row in result['charges'][0]['shares'])==Decimal('9999999999799999.99')
    with pytest.raises(HTTPException):service.calculate(rows,[charge('9999999999800000.00')])


@pytest.fixture
def allocation_api():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([SKU(id='sku',tenant_id='one',code='LOT-SKU',name='Test SKU',category='A',price=100,cost=5,stock=7),
            Supplier(id='supplier',tenant_id='one',name='Supplier',country='Test',language='ru',lead_days=1,moq=1,pack_size=1),
            SKU(id='foreign-sku',tenant_id='two',code='FOREIGN',name='Foreign',category='A',price=100,cost=5,stock=1)])
        db.add_all([PurchaseOrder(id='order',tenant_id='one',sku_id='sku',supplier_id='supplier',quantity=10,unit_cost=Decimal('10.00'),expected_on=now().date(),status='received'),
            PurchaseOrder(id='foreign-order',tenant_id='two',sku_id='foreign-sku',supplier_id='supplier',quantity=5,unit_cost=100,expected_on=now().date(),status='received')])
        for identity,quantity in [('a',3),('b',2)]:
            db.add(Receipt(id=identity,tenant_id='one',order_id='order',received=quantity,defective=1 if identity=='a' else 0,
                remaining=quantity-1,expires_on=date(2035,1,1),lot='Lot-'+identity,note='',quarantined=identity=='a'))
        db.add(Receipt(id='foreign',tenant_id='two',order_id='foreign-order',received=1,defective=0,remaining=1,expires_on=date(2035,1,1),lot='Foreign',note=''))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(lot_allocations.router)
    user={'id':'finance','tenant_id':'one','roles':['finance'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app,raise_server_exceptions=False) as client:yield client,engine,user
    engine.dispose()


def body(**changes):
    return {'receipts':[{'receipt_id':identity,'receipt_version':1,'order_version':1} for identity in ['b','a']],
        'charges':[charge('0.03')],'effective_on':now().date().isoformat(),'base_cost_source':'Supplier registered order',**changes}


def preview(client,payload):
    response=client.post('/lot-allocations/preview',json=payload)
    assert response.status_code==200,response.text
    return response.json()


def persist(client,payload,key='allocation-key'):
    report=preview(client,payload)
    result=client.post('/lot-allocations',json={**payload,'preview_hash':report['preview_hash'],'idempotency_key':key})
    assert result.status_code==200,result.text
    return result.json()


def test_preview_readonly_persist_immutable_evidence_no_existing_cost_or_posting(allocation_api):
    client,engine,_=allocation_api
    with Session(engine) as db:
        db.add(LotCost(tenant_id='one',receipt_id='a',effective_on=now().date(),base_cost_source='Separate manual invoice',charges=[],basis={},calculation={},total_cost=Decimal('9.99'),unit_cost=Decimal('3.33'),creator='finance'));db.commit()
    report=preview(client,body())
    assert report['possible_double_sourcing'] and report['existing_lot_costs'][0]['total_cost']=='9.99'
    assert report['result']['totals']['purchase_cost']=='50.00'
    assert next(row for row in report['bases'] if row['receipt_id']=='a')['received']==3  # not usable/remaining stock
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(LotChargeAllocation))==0
    saved=persist(client,body())
    assert saved['basis_current']['all_current'] and saved['posting_policy']==service.POLICY
    assert client.get('/lot-allocations').json()['items'][0]['totals']['total_cost']=='50.03'
    assert client.get('/lot-allocations').headers['cache-control']=='no-store'
    with Session(engine) as db:
        assert db.scalar(select(LotCost)).total_cost==Decimal('9.99')
        assert db.scalar(select(func.count()).select_from(FinanceLine))==0
        assert db.scalar(select(func.count()).select_from(Audit))==1
        assert db.scalar(select(func.count()).select_from(OutboxEvent))==1


def test_idempotent_original_snapshot_after_versions_change_and_conflicting_key(allocation_api):
    client,engine,_=allocation_api;payload=body();report=preview(client,payload)
    request={**payload,'preview_hash':report['preview_hash'],'idempotency_key':'same-key'}
    saved=client.post('/lot-allocations',json=request).json()
    with Session(engine) as db:
        receipt=db.get(Receipt,'a');receipt.version+=1;receipt.remaining=0;db.commit()
    repeated=client.post('/lot-allocations',json=request)
    assert repeated.status_code==200 and repeated.json()['unchanged']
    assert repeated.json()['result']==saved['result'] and not repeated.json()['basis_current']['all_current']
    assert client.post('/lot-allocations',json={**request,'note':'Different recorded source'}).status_code==409
    assert client.post('/lot-allocations',json={**request,'idempotency_key':'other-key'}).status_code==409


def test_tenant_and_role_rights_checked_for_preview_replay_and_history(allocation_api):
    client,_,user=allocation_api;saved=persist(client,body())
    user['roles']=['analyst']
    assert client.post('/lot-allocations/preview',json=body()).status_code==200
    assert client.post('/lot-allocations',json={**body(),'preview_hash':saved['preview_hash'],'idempotency_key':'allocation-key'}).status_code==403
    user['roles']=['buyer']
    assert client.get('/lot-allocations').status_code==403
    assert client.get('/lot-allocations/'+saved['id']).status_code==403
    user.update(roles=['finance'],tenant_id='two')
    assert client.get('/lot-allocations').json()['items']==[]
    assert client.get('/lot-allocations/'+saved['id']).status_code==404
    assert client.post('/lot-allocations/preview',json=body()).status_code==404


def test_foreign_related_reference_fails_without_writes(allocation_api):
    client,engine,_=allocation_api
    with Session(engine) as db:
        db.get(PurchaseOrder,'order').sku_id='foreign-sku';db.commit()
    assert client.post('/lot-allocations/preview',json=body()).status_code==404


def test_stale_price_even_without_version_change_invalidates_hash(allocation_api):
    client,engine,_=allocation_api;report=preview(client,body())
    with Session(engine) as db:
        db.get(PurchaseOrder,'order').unit_cost=Decimal('20.00');db.commit()
    response=client.post('/lot-allocations',json={**body(),'preview_hash':report['preview_hash'],'idempotency_key':'stale'})
    assert response.status_code==409
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(LotChargeAllocation))==0


def test_manual_weight_declaration_bound_to_hash_and_replay(allocation_api):
    client,_,_=allocation_api;payload=body()
    for selected,weight in zip(payload['receipts'],['1.000001','2.000002'],strict=True):selected.update(weight_kg=weight,weight_source_ref='Manual weight source')
    payload['charges']=[charge('0.02',method='manual_weight')]
    report=preview(client,payload)
    assert all(row['weight_verification']=='manual_declared_not_externally_verified' for row in report['bases'])
    changed={**payload,'receipts':[dict(row) for row in payload['receipts']]};changed['receipts'][0]['weight_kg']='3.000003'
    assert client.post('/lot-allocations',json={**changed,'preview_hash':report['preview_hash'],'idempotency_key':'weight'}).status_code==409
    saved=persist(client,payload,'weight')
    assert saved['result']['totals']['additional_cost']=='0.02'
    missing={**payload,'receipts':[dict(row) for row in payload['receipts']]};missing['receipts'][0].pop('weight_kg')
    assert client.post('/lot-allocations/preview',json=missing).status_code==422


def test_audit_failure_rolls_back_snapshot_and_outbox(allocation_api,monkeypatch):
    client,engine,_=allocation_api;report=preview(client,body())
    def fail(*args):raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(service,'log',fail)
    assert client.post('/lot-allocations',json={**body(),'preview_hash':report['preview_hash'],'idempotency_key':'rollback'}).status_code==500
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(LotChargeAllocation))==0
        assert db.scalar(select(func.count()).select_from(OutboxEvent))==0


def test_orm_immutable_history(allocation_api):
    client,engine,_=allocation_api;saved=persist(client,body())
    with Session(engine) as db:
        row=db.get(LotChargeAllocation,saved['id']);row.note='Overwritten'
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback();db.delete(row)
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback()


@pytest.mark.parametrize('change',[{'receipts':[{'receipt_id':'a','receipt_version':True,'order_version':1},{'receipt_id':'b','receipt_version':1,'order_version':1}]},
    {'receipts':[{'receipt_id':'a','receipt_version':1,'order_version':1}]*2}, {'charges':[charge(),charge()]},
    {'charges':[charge('NaN')]},{'charges':[charge('0.001')]},{'currency':'USD'},{'effective_on':'2099-01-01'},{'unknown_field':True}])
def test_bounded_strict_input_validation(allocation_api,change):
    client,_,_=allocation_api
    assert client.post('/lot-allocations/preview',json=body(**change)).status_code==422


def test_options_bounded_literal_search_cursor_and_tenant_chain(allocation_api):
    client,engine,user=allocation_api
    first=client.get('/lot-allocations/options?limit=1').json()
    assert len(first['items'])==1 and first['has_more']
    second=client.get('/lot-allocations/options',params={'limit':1,'cursor':first['next_cursor']}).json()
    assert len(second['items'])==1 and not second['has_more']
    assert first['items'][0]['receipt_id']!=second['items'][0]['receipt_id']
    assert first['items'][0]['unit_purchase_cost']=='10.00'
    assert client.get('/lot-allocations/options',params={'q':'%'}).json()['items']==[]
    assert client.get('/lot-allocations/options',params={'q':'LOT-SKU','cursor':first['next_cursor']}).status_code==422
    with Session(engine) as db:
        db.get(PurchaseOrder,'order').sku_id='foreign-sku';db.commit()
    assert client.get('/lot-allocations/options').json()['items']==[]


def test_persistence_lock_order_and_no_supplier_lock(allocation_api,monkeypatch):
    client,engine,user=allocation_api
    from sqlalchemy import event
    seen=[]
    def before_execute(connection,statement,*args):
        if getattr(statement,'_for_update_arg',None) is not None:
            seen.append(statement.get_final_froms()[0].name)
    event.listen(engine,'before_execute',before_execute)
    try:
        value=client.post('/lot-allocations/preview',json=body()).json()
        assert client.post('/lot-allocations',json={**body(),'preview_hash':value['preview_hash'],'idempotency_key':'lock-proof'}).status_code==200
    finally:event.remove(engine,'before_execute',before_execute)
    assert seen==['purchase_orders','skus','receipts']
