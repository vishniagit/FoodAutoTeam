"""Mounted internal workspaces preserve source and role boundaries."""
from datetime import date
from uuid import uuid4
from test_api import client,login


def test_operational_annotations_mount_without_changing_actual_sku(client):
    login(client)
    sku=client.get('/catalog').json()[0]
    path=f"/sku-attributes/{sku['id']}/attributes/dispatch_lead_days"
    empty=client.get(path)
    assert empty.status_code==200 and empty.json()['value'] is None
    body={'version':0,'sku_version':sku['version'],'value':0,'owner_role':'buyer','source_kind':'manual',
          'source_ref':'Synthetic warehouse register','effective_on':date.today().isoformat(),'idempotency_key':str(uuid4())}
    login(client,'designer')
    assert client.put(path,json=body).status_code==403
    login(client,'buyer')
    saved=client.put(path,json=body)
    assert saved.status_code==200,saved.text
    assert saved.json()['value']==0 and saved.json()['version']==1
    assert client.put(path,json=body).json()['version']==1
    history=client.get(path+'/history?limit=25').json()['items']
    assert len(history)==1 and history[0]['integrity_checked'] is False
    login(client)
    actual=next(row for row in client.get('/catalog').json() if row['id']==sku['id'])
    assert actual==sku


def test_growth_mounts_preserve_exact_role_read_permissions(client):
    login(client)
    for kind in ('reviews','content-cards','ideas'):
        response=client.get('/'+kind+'-page?limit=25')
        assert response.status_code==200,response.text
        assert len(response.json()['items'])<=25
        assert client.get('/growth-read/'+kind+'/summary').status_code==200
    login(client,'logistician')
    for kind in ('reviews','content-cards','ideas'):
        assert client.get('/'+kind+'-page?limit=25').status_code==403
    login(client)
    assert client.get('/process-raci/missing/versions/1/source').status_code==404


def test_core_field_source_mount_captures_actual_value_without_catalog_rewrite(client):
    login(client)
    sku=client.get('/catalog').json()[0]
    path=f"/core-field-provenance/{sku['id']}/fields/name"
    current=client.get(path).json()
    assert current['actual_value']==sku['name'] and current['binding']['version']==0
    body={'version':0,'sku_version':current['sku_version'],'field_value_hash':current['field_value_hash'],
          'owner_role':'buyer','source_system':'manual','source_ref':'Synthetic source register',
          'effective_on':date.today().isoformat(),'idempotency_key':str(uuid4())}
    login(client,'buyer')
    assert client.put(path,json=body).status_code==403
    login(client)
    response=client.put(path,json=body)
    assert response.status_code==200,response.text
    assert client.get(path).json()['binding']['owner_role']=='buyer'
    actual=next(row for row in client.get('/catalog').json() if row['id']==sku['id'])
    assert actual==sku


def test_legacy_rule_write_requires_same_config_cas_and_idempotency(client):
    login(client)
    rule=client.get('/automation').json()[0]
    path='/automation/'+rule['id']
    before=client.get('/automation-config/rules/'+rule['id']).json()
    assert before['configuration']['config_version']==1
    assert client.put(path,json={'enabled':False,'threshold':123}).status_code==422
    body={'version':1,'enabled':False,'threshold':123,'schedule_minutes':0,
          'source_note':'Synthetic explicit configuration','idempotency_key':str(uuid4())}
    assert client.put(path,json=body).status_code==200
    assert client.put(path,json=body).status_code==200
    history=client.get('/automation-config/rules/'+rule['id']+'/history-page?limit=25').json()['items']
    assert len(history)==2 and {row['action'] for row in history}=={'observed_current','configured'}
