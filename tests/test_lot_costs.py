from datetime import date, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Audit, now
from apps.api.workspace_models import Receipt, PurchaseOrder, Supplier, FinanceLine
from apps.api.cost_models import LotCost, LotCostRevision
from apps.api.services.lot_costs import calculate
from test_api import client, login


def create_lot(tenant='demo',received=3,defective=0,quarantined=False):
    with Session(app.state.engine) as db:
        identity=str(uuid4())
        sku=SKU(tenant_id=tenant,code='COST-'+identity,name='Товар партии',category='Тест',stock=received-defective,price=Decimal('100'),cost=Decimal('7'))
        supplier=Supplier(tenant_id=tenant,name='Поставщик '+identity,country='Россия',language='Русский',lead_days=1,moq=1,pack_size=1)
        db.add_all([sku,supplier]);db.flush()
        order=PurchaseOrder(tenant_id=tenant,sku_id=sku.id,supplier_id=supplier.id,quantity=max(1,received),unit_cost=Decimal('10'),expected_on=now().date(),status='received')
        db.add(order);db.flush()
        receipt=Receipt(tenant_id=tenant,order_id=order.id,received=received,defective=defective,remaining=received-defective,expires_on=date(2030,1,1),lot='LOT-'+identity,note='',quarantined=quarantined)
        db.add(receipt);db.commit()
        return receipt.id,order.id,sku.id


def body(receipt,**extra):
    return {'receipt_id':receipt,'receipt_version':1,'order_version':1,'currency':'RUB','effective_on':now().date().isoformat(),
        'base_cost_source':'Накладная поставщика № 10','charges':[{'kind':'freight','amount':'0.01','source_ref':'Счёт перевозчика № 12'}],'note':'Ручное подтверждение',**extra}


def test_decimal_allocation_both_rounding_signs_and_zero():
    basis={'received':3,'unit_purchase_cost':'10.00'}
    for amount,residual,high in [('0.01','0.01',1),('0.02','-0.01',2)]:
        result=calculate(basis,[{'amount':amount}]);a=result['allocation']
        assert result['rounding_residual']==residual and a['units_at_plus_cent']==high
        assert Decimal(a['unit_cost_floor'])*a['units_at_floor']+Decimal(a['unit_cost_plus_cent'])*a['units_at_plus_cent']==Decimal(result['total_cost'])
    with pytest.raises(HTTPException):calculate({'received':0,'unit_purchase_cost':'10'},[])
    with pytest.raises(HTTPException):calculate(basis,[{'amount':'-0.01'}])
    with pytest.raises(HTTPException):calculate({'received':10000000,'unit_purchase_cost':'9999999999999999.99'},[])


def test_cost_workflow_sources_history_and_no_posting_side_effect(client):
    login(client);receipt,order,sku=create_lot()
    result=client.post('/v3/finance/advanced/lot-costs',json=body(receipt));assert result.status_code==201,result.text
    row=result.json();assert row['total_cost']=='30.01' and row['unit_cost']=='10.00' and row['basis_current']
    assert row['posting_policy']=='manual_provenance_only'
    assert client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).status_code==409
    edited=client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(receipt,version=1,charges=[{'kind':'duty','amount':'0.02','source_ref':'Таможенная декларация № 2'}]))
    assert edited.status_code==200 and edited.json()['version']==2
    assert client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(receipt,version=1)).status_code==409
    finalized=client.post(f'/v3/finance/advanced/lot-costs/{row['id']}/finalize',json={'version':2,'receipt_version':1,'order_version':1})
    assert finalized.status_code==200 and finalized.json()['status']=='finalized' and finalized.json()['version']==3
    assert client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(receipt,version=3)).status_code==422
    assert client.post(f'/v3/finance/advanced/lot-costs/{row['id']}/finalize',json={'version':3,'receipt_version':1,'order_version':1}).status_code==422
    history=client.get(f'/v3/finance/advanced/lot-costs/{row['id']}/history').json()
    assert [h['version'] for h in history]==[1,2,3]
    assert history[0]['snapshot']['charges'][0]['kind']=='freight' and history[1]['snapshot']['charges'][0]['kind']=='duty'
    assert history[2]['snapshot']['finalized_by']
    with Session(app.state.engine) as db:
        assert db.get(SKU,sku).cost==Decimal('7') and db.get(SKU,sku).stock==3
        assert db.get(Receipt,receipt).remaining==3 and db.get(PurchaseOrder,order).version==1
        assert not db.scalars(select(FinanceLine)).all()
        assert len(db.scalars(select(LotCostRevision)).all())==3


@pytest.mark.parametrize('target', ['receipt','order','price_without_version'])
def test_stale_basis_blocks_finalization_and_requires_explicit_refresh(client,target):
    login(client);receipt,order,_=create_lot();row=client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).json()
    with Session(app.state.engine) as db:
        if target=='receipt':db.get(Receipt,receipt).version+=1
        elif target=='order':db.get(PurchaseOrder,order).version+=1
        else:db.get(PurchaseOrder,order).unit_cost=Decimal('11')
        db.commit()
    assert not client.get('/v3/finance/advanced/lot-costs').json()[0]['basis_current']
    versions={'receipt_version':2 if target=='receipt' else 1,'order_version':2 if target=='order' else 1}
    assert client.post(f'/v3/finance/advanced/lot-costs/{row['id']}/finalize',json={'version':1,**versions}).status_code==409
    revised=client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(receipt,version=1,**versions));assert revised.status_code==200,revised.text
    assert client.post(f'/v3/finance/advanced/lot-costs/{row['id']}/finalize',json={'version':2,**versions}).status_code==200


def test_quarantine_defects_and_historical_finalized_basis(client):
    login(client);receipt,order,_=create_lot(defective=1,quarantined=True)
    row=client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).json()
    assert row['basis']['received']==3 and row['basis']['defective']==1 and row['total_cost']=='30.01'
    assert client.post(f'/v3/finance/advanced/lot-costs/{row['id']}/finalize',json={'version':1,'receipt_version':1,'order_version':1}).status_code==200
    with Session(app.state.engine) as db:
        db.get(Receipt,receipt).version+=1;db.get(Receipt,receipt).quarantined=False;db.commit()
    item=client.get('/v3/finance/advanced/lot-costs').json()[0]
    assert not item['basis_current'] and item['status']=='finalized' and item['total_cost']=='30.01'


def test_tenant_links_rights_and_visibility(client):
    login(client);receipt,order,_=create_lot();foreign,_,_=create_lot('foreign')
    assert client.post('/v3/finance/advanced/lot-costs',json=body(foreign)).status_code==404
    row=client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).json()
    with Session(app.state.engine) as db:
        other=LotCost(tenant_id='foreign',receipt_id=foreign,currency='RUB',effective_on=now().date(),base_cost_source='Факт',charges=[],basis={},calculation={},total_cost=Decimal('1'),unit_cost=Decimal('1'),creator='foreign');db.add(other);db.commit();identity=other.id
    assert client.get(f'/v3/finance/advanced/lot-costs/{identity}/history').status_code==404
    assert client.put(f'/v3/finance/advanced/lot-costs/{identity}',json=body(receipt,version=1)).status_code==404
    assert all(o['receipt_id']!=foreign for o in client.get('/v3/finance/advanced/lot-costs/options').json())
    assert all(o['id']!=identity for o in client.get('/v3/finance/advanced/lot-costs').json())
    login(client,'analyst');assert client.get('/v3/finance/advanced/lot-costs').status_code==200 and client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).status_code==403
    login(client,'buyer');assert client.get('/v3/finance/advanced/lot-costs').status_code==403 and client.get('/v3/finance/advanced/lot-costs/options').status_code==403
    login(client,'finance');assert client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(receipt,version=1)).status_code==200
    login(client)
    with Session(app.state.engine) as db:
        db.get(PurchaseOrder,order).tenant_id='foreign';db.commit()
    assert client.post(f'/v3/finance/advanced/lot-costs/{row['id']}/finalize',json={'version':2,'receipt_version':1,'order_version':1}).status_code==404


@pytest.mark.parametrize('extra', [{'currency':'USD'},{'effective_on_offset':1},{'base_cost_source':'  '},{'charges':[{'kind':'tax','amount':'-1','source_ref':'Документ'}]},{'charges':[{'kind':'freight','amount':'NaN','source_ref':'Документ'}]},{'charges':[{'kind':'certification','amount':'0.001','source_ref':'Документ'}]},{'charges':[{'kind':'unknown','amount':'1','source_ref':'Документ'}]}])
def test_bad_inputs_do_not_create_cost(client,extra):
    # Resolve tomorrow when this case runs, rather than during collection.
    extra=dict(extra)
    if 'effective_on_offset' in extra:
        extra['effective_on']=(now().astimezone(ZoneInfo('Europe/Moscow')).date()+timedelta(days=extra.pop('effective_on_offset'))).isoformat()
    login(client);receipt,_,_=create_lot();assert client.post('/v3/finance/advanced/lot-costs',json=body(receipt,**extra)).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(LotCost)).all()


def test_zero_lot_stale_create_and_draft_reparent_block(client):
    login(client);empty,_,_=create_lot(received=0)
    assert client.post('/v3/finance/advanced/lot-costs',json=body(empty)).status_code==422
    receipt,_,_=create_lot();assert client.post('/v3/finance/advanced/lot-costs',json=body(receipt,receipt_version=2)).status_code==409
    row=client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).json();other,_,_=create_lot()
    assert client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(other,version=1)).status_code==422


def test_cost_revision_and_cas_rollback_on_audit_failure(client,monkeypatch):
    login(client);receipt,_,_=create_lot();row=client.post('/v3/finance/advanced/lot-costs',json=body(receipt)).json()
    def fail(*args,**kwargs):raise RuntimeError('audit unavailable')
    monkeypatch.setattr('apps.api.domains.lot_costs.log',fail)
    with pytest.raises(RuntimeError):client.put(f'/v3/finance/advanced/lot-costs/{row['id']}',json=body(receipt,version=1,charges=[]))
    with Session(app.state.engine) as db:
        item=db.get(LotCost,row['id']);assert item.version==1 and item.total_cost==Decimal('30.01')
        assert len(db.scalars(select(LotCostRevision)).all())==1
