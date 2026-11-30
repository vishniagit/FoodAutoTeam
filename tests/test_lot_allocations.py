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
