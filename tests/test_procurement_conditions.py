"""Purchasing constraints follow explicit current SKU sources, not supplier defaults."""
from datetime import timedelta
from uuid import uuid4
from types import SimpleNamespace
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import SKU
from apps.api.workspace_models import Supplier, PurchaseOrder
from apps.api.supplier_sku_models import SupplierSKUCondition as Binding, SKUProcurementParameter as Parameter
from apps.api.services.marketplace_reports import today
from apps.api.services.procurement_conditions import merge


def setup(client):
    login(client)
    supplier = client.post('/suppliers', json={'name': 'Explicit purchasing '+uuid4().hex[:6], 'country': 'RU', 'moq': 1, 'pack_size': 1, 'lead_days': 45}).json()['id']
    sku = client.get('/catalog').json()[0]
    return sku, supplier


def terms(client, sku, supplier, *, version=0, **extra):
    with Session(app.state.engine) as db:
        sv = db.get(Supplier, supplier).version
        product = db.get(SKU, sku['id'])
        sku_version = product.version
    response = client.put(f'/supplier-sku-conditions/pair/{sku["id"]}/{supplier}', json={
        'version': version, 'sku_version': sku_version, 'supplier_version': sv, 'assignment': 'primary', 'state': 'active',
        'lead_days': 4, 'moq': 100, 'pack_units': 12, 'source_ref': 'Synthetic signed specification',
        'effective_on': str(today()), 'idempotency_key': str(uuid4()), **extra})
    assert response.status_code == 200, response.text
    return response.json()


def conditions(client, sku, supplier):
    response = client.get('/v2/supply/order-conditions', params={'sku_id': sku['id'], 'supplier_id': supplier})
    assert response.status_code == 200, response.text
    return response.json()


def order(client, sku, supplier, quantity, **extra):
    return client.post('/purchase-orders', json={'sku_id': sku['id'], 'supplier_id': supplier,
        'quantity': quantity, 'unit_cost': '7.00', 'expected_on': str(today()+timedelta(days=5)), **extra})


def parameter(client, sku, supplier, **extra):
    response = client.post('/v2/supply/parameters/batch', json={'items': [{'sku_id': sku['id'], 'supplier_id': supplier, 'version': 0,
        'production_days': 3, 'delivery_days': 1, 'moq': 100, 'pack_units': 12, 'safety_days': 7, 'shelf_life_days': 180,
        'unit_price': '7.00', 'source_ref': 'Synthetic current purchase specification', 'effective_on': str(today()), **extra}]})
    assert response.status_code == 200, response.text
    return response.json()


def test_explicit_pair_controls_direct_and_batch_orders_not_supplier_defaults(client):
    sku, supplier = setup(client)
    terms(client, sku, supplier)
    c = conditions(client, sku, supplier)
    assert c['ready'] and c['moq'] == 100 and c['pack_size'] == 12 and c['lead_days'] == 4
    assert order(client, sku, supplier, 1).status_code == 422
    assert order(client, sku, supplier, 100).status_code == 422
    created = order(client, sku, supplier, 108, conditions_fingerprint=c['fingerprint'])
    assert created.status_code == 201, created.text
    identity = created.json()['id']
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 1, 'conditions_fingerprint': c['fingerprint']}).status_code == 200
    preview = client.post('/v2/supply/orders/preview', json={'idempotency_key': str(uuid4()), 'items': [{
        'sku_id': sku['id'], 'sku_version': sku['version'], 'supplier_id': supplier, 'supplier_version': 1,
        'quantity': 1, 'unit_cost': '7', 'expected_on': str(today()+timedelta(days=5))}]})
    assert preview.status_code == 422
    with Session(app.state.engine) as db:
        saved = db.get(PurchaseOrder, identity)
        assert saved.conditions_basis['fingerprint'] == c['fingerprint'] and saved.conditions_basis['sources'][0]['kind'] == 'supplier_sku'


def test_unknown_terms_block_new_orders_and_legacy_drafts_need_explicit_review(client):
    sku, supplier = setup(client)
    c = conditions(client, sku, supplier)
    assert c['state'] == 'incomplete' and c['moq'] is c['pack_size'] is c['lead_days'] is None
    created = order(client, sku, supplier, 1)
    assert created.status_code == 422, created.text
    # An already saved historical draft can still be corrected explicitly.
    with Session(app.state.engine) as db:
        legacy = PurchaseOrder(tenant_id='demo',sku_id=sku['id'],supplier_id=supplier,quantity=1,
                               unit_cost=7,expected_on=today()+timedelta(days=5),status='draft')
        db.add(legacy);db.commit();identity=legacy.id
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 1}).status_code == 422
    terms(client, sku, supplier)
    c = conditions(client, sku, supplier)
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 1}).status_code == 422
    updated = client.patch('/purchase-orders/'+identity, json={'action': 'refresh_conditions', 'version': 1,
        'conditions_fingerprint': c['fingerprint'], 'quantity': 108})
    assert updated.status_code == 200, updated.text
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 2}).status_code == 200
    with Session(app.state.engine) as db:
        saved = db.get(PurchaseOrder, identity)
        assert saved.quantity == 108 and saved.status == 'approved'


def test_source_changes_require_refresh_and_old_hash_never_creates_order(client):
    sku, supplier = setup(client)
    terms(client, sku, supplier)
    before = conditions(client, sku, supplier)
    identity = order(client, sku, supplier, 108).json()['id']
    terms(client, sku, supplier, version=1, lead_days=5)
    assert order(client, sku, supplier, 108, conditions_fingerprint=before['fingerprint']).status_code == 409
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 1}).status_code == 409
    current = conditions(client, sku, supplier)
    assert client.patch('/purchase-orders/'+identity, json={'action': 'refresh_conditions', 'version': 1,
        'conditions_fingerprint': current['fingerprint']}).status_code == 200
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 1}).status_code == 409
    assert client.patch('/purchase-orders/'+identity, json={'action': 'approve', 'version': 2}).status_code == 200
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.supplier_id == supplier)) == 1


def test_current_parameter_source_does_not_override_conflicting_pair(client):
    sku, supplier = setup(client)
    terms(client, sku, supplier)
    parameter(client, sku, supplier, moq=200)
    c = conditions(client, sku, supplier)
    assert c['state'] == 'conflict' and c['conflicts'] == ['moq'] and c['moq'] is None
    assert not any(p['sku_id'] == sku['id'] for p in client.get('/v2/supply/orders').json()['primary'])
    assert order(client, sku, supplier, 108).status_code == 422


def test_stale_future_and_suspended_bindings_never_autofill_primary(client):
    sku, supplier = setup(client)
    terms(client, sku, supplier)
    def primary(): return [p for p in client.get('/v2/supply/orders').json()['primary'] if p['sku_id'] == sku['id']]
    assert primary()
    with Session(app.state.engine) as db:
        row = db.scalar(select(Binding).where(Binding.supplier_id == supplier))
        row.effective_on = today()+timedelta(days=1)
        db.commit()
    assert not primary() and conditions(client, sku, supplier)['sources'][0]['state'] == 'future'
    with Session(app.state.engine) as db:
        row = db.scalar(select(Binding).where(Binding.supplier_id == supplier))
        row.effective_on = today(); row.state = 'suspended'; db.commit()
    assert not primary()
    with Session(app.state.engine) as db:
        row = db.scalar(select(Binding).where(Binding.supplier_id == supplier))
        row.state = 'active'; db.get(Supplier, supplier).version += 1; db.commit()
    assert not primary() and conditions(client, sku, supplier)['sources'][0]['state'] == 'stale'


def test_same_values_merge_and_explicit_parameter_can_supply_missing_pair_field(client):
    sku, supplier = setup(client)
    terms(client, sku, supplier, moq=None)
    parameter(client, sku, supplier)
    c = conditions(client, sku, supplier)
    assert c['ready'] and c['moq'] == 100 and len(c['sources']) == 2
    assert c['field_sources']['moq'] == ['sku_parameters']
    assert c['field_sources']['pack_size'] == ['supplier_sku', 'sku_parameters']


def test_source_access_and_tenant_scope(client):
    sku, supplier = setup(client)
    login(client, 'viewer')
    assert client.get('/v2/supply/order-conditions', params={'sku_id': sku['id'], 'supplier_id': supplier}).status_code == 403
    login(client)
    assert client.get('/v2/supply/order-conditions', params={'sku_id': 'foreign', 'supplier_id': supplier}).status_code == 404


def test_pure_merge_keeps_missing_and_excluded_values_unknown():
    sku = SimpleNamespace(id='sku', version=1, status='active')
    supplier = SimpleNamespace(id='supplier', version=1, status='active', moq=999, pack_size=999, lead_days=999)
    source = {'kind': 'supplier_sku', 'id': 'source', 'version': 1, 'state': 'future', 'values': {'moq': 100, 'pack_size': 12, 'lead_days': 4}}
    result = merge(sku, supplier, [source], today())
    assert not result['ready'] and result['moq'] is result['pack_size'] is result['lead_days'] is None


def test_parameters_only_supplier_is_consistent_between_sourcing_and_orders(client):
    sku, supplier = setup(client)
    parameter(client, sku, supplier)
    sourcing = next(row for row in client.get('/v2/supply/sourcing').json()['items'] if row['sku_id'] == sku['id'])
    assert sourcing['state'] == 'single' and sourcing['conditions_supplier_id'] == supplier
    assert any(row['sku_id'] == sku['id'] and row['supplier_id'] == supplier for row in client.get('/v2/supply/orders').json()['primary'])


def test_inactive_pair_is_not_revived_by_another_parameter_source(client):
    sku, supplier = setup(client)
    terms(client, sku, supplier)
    parameter(client, sku, supplier)
    terms(client, sku, supplier, version=1, state='suspended')
    c = conditions(client, sku, supplier)
    assert not c['ready'] and c['state'] == 'review'
    assert not any(row['sku_id'] == sku['id'] for row in client.get('/v2/supply/orders').json()['primary'])


def test_missing_legacy_planning_parameters_stay_unknown_in_frozen_replay(planning):
    from sqlalchemy import delete
    from apps.api.domains.forecast_decisions import router
    c, engine, _ = planning
    c.app.include_router(router)
    with Session(engine) as db:
        db.execute(delete(Parameter).where(Parameter.tenant_id == 'one'))
        db.commit()
    response = c.post('/forecast-decisions', json={'sku_id': 'one', 'supplier_id': 'supplier-one', 'title': 'Unknown purchasing conditions'})
    assert response.status_code == 201, response.text
    data = response.json()
    assert data['result_snapshot']['recommendation']['blocked'] and data['result_snapshot']['recommendation']['quantity'] is None
    assert c.get('/forecast-decisions/'+data['id']+'/replay').json()['matches']
    assert c.post('/forecast-decisions/'+data['id']+'/decision', json={'action': 'approve', 'version': 1}).status_code == 422


from test_planning import planning  # noqa: E402,F401


import pytest  # noqa: E402


@pytest.mark.parametrize('mode,scope', [('baseline',None),('seasonal',None),('baseline',{'channel':'WB','manual_account_label':'conditions-history'}),('seasonal',{'channel':'WB','manual_account_label':'conditions-history'})])
@pytest.mark.parametrize('manual',[False,True])
def test_review_terms_block_every_planning_variant_and_frozen_decision(client,mode,scope,manual):
    from apps.api.workspace_models import SalesDay
    sku, supplier = setup(client)
    terms(client,sku,supplier,state='suspended')
    parameter(client,sku,supplier)
    with Session(app.state.engine) as db:
        for index in range(1,31):
            db.add(SalesDay(tenant_id='demo',sku_id=sku['id'],channel='WB',account='conditions-history',
                day=today()-timedelta(days=index),units=3,stock=100,revenue=300))
        db.commit()
    body={'sku_id':sku['id'],'supplier_id':supplier,'forecast_mode':mode,'demand_scope':scope}
    if manual:body.update(lead_days=1,moq=1,pack_size=1)
    response=client.post('/planning/preview',json=body)
    assert response.status_code==200,response.text
    result=response.json()
    assert result['recommendation']['blocked'] and result['recommendation']['quantity'] is None
    assert 'conditions_review' in result['parameters']['missing_parameters']
    assert result['parameters']['conditions_reason'] and not result['parameters']['purchasing_conditions_confirmed']
    saved=client.post('/forecast-decisions',json={**body,'title':'Review of suspended purchasing terms'})
    assert saved.status_code==201,saved.text
    identity=saved.json()['id']
    assert client.post('/forecast-decisions/'+identity+'/decision',json={'version':1,'action':'approve'}).status_code==422
    replay=client.get('/forecast-decisions/'+identity+'/replay')
    assert replay.status_code==200,replay.text
    assert replay.json()['matches']
