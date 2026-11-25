"""Regressions behind the supply screens: split stock, source freshness and zero lead time."""
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace import sku
from apps.api.main import app
from apps.api.models import SKU
from apps.api.workspace_models import Supplier
from apps.api.domains.workspace_v2 import supply_line


def product(channels):
    return {'id':'p','code':'P','name':'Товар','version':1,'unit_factor_confirmed':True,'channels':channels}


def channel(stock,units=30):return {'stock':stock,'units':units,'sales_complete':True}


def configured_basis(pack=1):
    supplier=SimpleNamespace(id='s',name='Поставщик',version=1,lead_days=10,moq=1,pack_size=1)
    condition=SimpleNamespace(supplier_id='s',sku_version=1,supplier_version=1,lead_days=0,moq=1,pack_units=pack)
    return ({'p':condition},{'s':supplier},21,0)


def test_surplus_on_one_marketplace_does_not_hide_shortage_on_another():
    row=supply_line(product({'wb':channel(1000),'ozon':channel(0)}),configured_basis())
    assert not row['enough'] and row['quantity']==21
    row=supply_line(product({'wb':channel(1000),'ozon':channel(30)}),configured_basis())
    assert row['enough'] and row['quantity']==0


def test_explicit_zero_supplier_lead_time_is_preserved():
    row=supply_line(product({'wb':channel(0)}),configured_basis())
    assert row['lead_days']==0 and row['quantity']==21


def test_s1_lead_time_informs_planning_without_confirming_supplier_terms():
    conditions, suppliers, target, _ = configured_basis()
    conditions['p'].lead_days = None
    row = supply_line(product({'wb': channel(10)}), (conditions, suppliers, target, 14))
    assert row['lead_days'] == 14 and row['days_stock'] == '10.0'
    assert row['missing_parameters'] == ['lead_days'] and row['quantity'] is None


def test_missing_parameters_keep_stock_visible_without_a_purchase_estimate():
    row=supply_line(product({'wb':channel(1000),'ozon':channel(0)}),({},{},21,0))
    assert row['quantity'] is None and row['estimate_quantity'] is None
    assert row['stock']==1000 and row['days_stock']=='0.0' and row['enough'] is False
    assert row['parameters_complete'] is False
    assert set(row['missing_parameters'])=={'supplier','lead_days','moq','pack_units'}
    assert row['reason']=='Сверьте актуального поставщика и параметры закупки'


def test_unknown_pair_pack_does_not_use_the_supplier_hint():
    row=supply_line(product({'wb':channel(0)}),configured_basis(pack=None))
    assert row['quantity'] is None and row['estimate_quantity'] is None
    assert row['missing_parameters']==['pack_units'] and row['pack_size'] is None


def test_changed_product_marks_primary_terms_outdated_without_losing_replacement_identity(client):
    login(client);p=sku(client)
    sid=client.post('/suppliers',json={'name':'Свежесть условий '+uuid4().hex[:6],'country':'Россия'}).json()['id']
    data=client.get('/v2/supply/sourcing').json();item=next(i for i in data['items'] if i['sku_id']==p['id']);supplier=next(s for s in data['suppliers'] if s['id']==sid)
    response=client.put(f"/supplier-sku-conditions/pair/{p['id']}/{sid}",json={'version':0,'sku_version':item['sku_version'],'supplier_version':supplier['version'],'assignment':'primary','state':'active','source_ref':'Письмо поставщика','effective_on':data['today'],'idempotency_key':str(uuid4())})
    assert response.status_code==200,response.text
    before=next(i for i in client.get('/v2/supply/sourcing').json()['items'] if i['sku_id']==p['id'])
    assert before['state']=='single' and not before['bindings'][0]['outdated']
    with Session(app.state.engine) as db:
        current=db.get(SKU,p['id']);current.version+=1;db.commit()
    after=next(i for i in client.get('/v2/supply/sourcing').json()['items'] if i['sku_id']==p['id'])
    assert after['state']=='none' and after['bindings'][0]['outdated'] and after['primary_id']==before['primary_id']
    assert after['conditions_supplier_id'] is None
    assert not any(row['sku_id']==p['id'] for row in client.get('/v2/supply/orders').json()['primary'])
    old=next(row for row in after['bindings'] if row['id']==after['primary_id'])
    replacement=client.post('/suppliers',json={'name':'Замена '+uuid4().hex[:6],'country':'Россия'}).json()['id']
    data=client.get('/v2/supply/sourcing').json();supplier=next(row for row in data['suppliers'] if row['id']==replacement)
    response=client.put(f"/supplier-sku-conditions/pair/{p['id']}/{replacement}",json={
        'version':0,'sku_version':after['sku_version'],'supplier_version':supplier['version'],
        'assignment':'primary','state':'active','source_ref':'Новое письмо поставщика','effective_on':data['today'],
        'lead_days':0,'moq':1,'pack_units':1,'idempotency_key':str(uuid4()),
        'replace_primary':{'binding_id':after['primary_id'],'version':old['version']}})
    assert response.status_code==200,response.text
    replaced=next(row for row in client.get('/v2/supply/sourcing').json()['items'] if row['sku_id']==p['id'])
    assert replaced['conditions_supplier_id']==replacement and replaced['primary_id']!=after['primary_id']
    demoted=next(row for row in replaced['bindings'] if row['id']==old['id'])
    assert demoted['assignment']=='reserve' and demoted['version']==old['version']+1


def test_sent_rfq_explains_changed_sources_without_offering_draft_refresh(client):
    login(client);p=sku(client)
    sid=client.post('/suppliers',json={'name':'КП источник '+uuid4().hex[:6],'country':'Россия'}).json()['id']
    data=client.get('/v2/supply/rfq').json();supplier=next(s for s in data['suppliers'] if s['id']==sid);item=next(x for x in data['products'] if x['id']==p['id'])
    body={'supplier_id':sid,'sku_id':p['id'],'supplier_version':supplier['version'],'sku_version':item['version'],'quantity':10,'deadline_at':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),'conditions':'Условия упаковки','conditions_source':'Спецификация','idempotency_key':str(uuid4())}
    created=client.post('/rfqs',json=body);assert created.status_code==201,created.text
    row=next(r for r in client.get('/v2/supply/rfq').json()['items'] if r['supplier_id']==sid)
    outgoing=client.post(f"/rfqs/{row['id']}/events",json={'version':row['version'],'kind':'outgoing','occurred_at':datetime.now(timezone.utc).isoformat(),'source':'Почта','note':'Отправлено поставщику','idempotency_key':str(uuid4())});assert outgoing.status_code==200,outgoing.text
    with Session(app.state.engine) as db:
        current=db.get(Supplier,sid);current.version+=1;db.commit()
    row=next(r for r in client.get('/v2/supply/rfq').json()['items'] if r['supplier_id']==sid)
    assert row['status']=='waiting' and row['stale'] and 'новый запрос' in row['next']
