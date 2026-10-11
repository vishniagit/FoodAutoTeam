from datetime import timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task,Audit,now
from apps.api.workspace_models import ImportBatch,IntegrationAccount
from apps.api.stream_models import StreamDefinition,StreamCheckpoint,StreamReprocessRequest
from test_api import client,login
from test_workspace import ledger


def config(**extra):return {'template_key':'local.finance','account_scope':'local','name':'Ручные отчёты WB','import_stream':'finance:WB:main','active':True,'interval_minutes':1440,**extra}


def report(client):
    payload=ledger(client,[{'article':'revenue','amount':'100.00'},{'article':'cost','amount':'-30.00'}])
    response=client.post('/ledger/import',json=payload);assert response.status_code==200,response.text
    return payload,response.json()['id']


def setup(client):
    login(client);payload,batch=report(client)
    created=client.post('/streams',json=config());assert created.status_code==201,created.text
    return created.json(),payload,batch


def checkpoint(**extra):return {'version':0,'cursor_kind':'page','cursor_value':'2','declared_as_of':(now()-timedelta(minutes=1)).isoformat(),'source_ref':'Проверена страница источника',**extra}


def request_body(batch,**extra):return {'version':1,'batch_id':batch,'start':now().date().isoformat(),'end':now().date().isoformat(),'reason':'Перепроверить корректировку отчёта','idempotency_key':'request-001',**extra}


def test_registry_versions_no_external_state_and_financial_permissions(client):
    row,_,_=setup(client)
    assert row['connected'] is False and row['executor_state']=='manual_only' and row['schedule_policy']=='metadata_only'
    assert client.post('/streams',json=config()).status_code==409
    updated=client.put('/streams/'+row['id'],json=config(version=1,interval_minutes=60));assert updated.status_code==200 and updated.json()['version']==2
    assert client.put('/streams/'+row['id'],json=config(version=1)).status_code==409
    assert client.put('/streams/'+row['id'],json=config(version=2,template_key='local.catalog')).status_code==422
    login(client,'designer')
    assert not client.get('/streams').json()
    assert all(not t['financial'] for t in client.get('/streams/templates').json())
    assert client.get('/streams/'+row['id']+'/batches').status_code==403
    assert client.post('/streams',json=config()).status_code==403
    login(client,'finance')
    assert client.get('/streams').json()[0]['id']==row['id'] and client.post('/streams',json=config()).status_code==403


def test_checkpoint_cas_history_backwards_reset_and_no_token_audit(client):
    row,_,_=setup(client);path='/streams/'+row['id']+'/checkpoint'
    first=client.put(path,json=checkpoint());assert first.status_code==200,first.text
    assert first.json()['checkpoint_version']==1 and first.json()['version']==1
    assert client.put(path,json=checkpoint()).status_code==409
    assert client.put(path,json=checkpoint(version=1,cursor_value='1')).status_code==422
    reset=client.put(path,json=checkpoint(version=1,cursor_value='1',reset=True,source_ref='Сброс после подтверждённого сбоя'))
    assert reset.status_code==200 and reset.json()['checkpoint_version']==2
    history=client.get('/streams/'+row['id']+'/checkpoints').json()
    assert [h['version'] for h in history]==[1,2] and history[0]['position']['cursor_value']=='2' and history[1]['position']['reset']
    with Session(app.state.engine) as db:
        entries=db.scalars(select(Audit).where(Audit.action=='stream.checkpoint_recorded')).all()
        assert all('cursor_value' not in a.detail and 'source_ref' not in a.detail for a in entries)


@pytest.mark.parametrize('extra',[{'cursor_value':'eyJfake-token'},{'cursor_kind':'offset','cursor_value':'-1'},{'declared_as_of':'2026-01-01T10:00:00'},{'declared_as_of':'2100-01-01T10:00:00Z'},{'source_ref':'Bearer secret-token'},{'source_ref':'api_key=secret'},{'cursor_kind':'date','cursor_value':'2100-01-01'},{'version':True},{'secret_token':'do-not-store'}])
def test_invalid_checkpoint_and_secret_input_never_persist(client,extra):
    row,_,_=setup(client)
    assert client.put('/streams/'+row['id']+'/checkpoint',json=checkpoint(**extra)).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(StreamCheckpoint)).all()


def test_request_idempotent_verified_only_changed_actual_revision_and_task_closed(client):
    row,payload,batch=setup(client);path='/streams/'+row['id']+'/reprocess'
    result=client.post(path,json=request_body(batch));assert result.status_code==201,result.text
    request=result.json();assert request['status']=='pending'
    duplicate=client.post(path,json=request_body(batch));assert duplicate.status_code==200 and duplicate.json()['id']==request['id']
    assert client.post(path,json=request_body(batch,reason='Другая причина')).status_code==409
    action='/streams/reprocess-requests/'+request['id']
    assert client.patch(action,json={'version':1,'action':'verify','evidence_batch_id':batch}).status_code==409
    payload['rows'][0]['amount']='101.00';payload['control_total']='71.00'
    assert client.post('/ledger/import',json=payload).status_code==200
    verified=client.patch(action,json={'version':1,'action':'verify','evidence_batch_id':batch})
    assert verified.status_code==200,verified.text
    assert verified.json()['status']=='verified' and verified.json()['evidence']['revision']==2
    assert verified.json()['evidence']['period_completeness']=='date_boundaries_only'
    assert client.patch(action,json={'version':2,'action':'cancel'}).status_code==422
    with Session(app.state.engine) as db:
        tasks=db.scalars(select(Task).where(Task.source=='stream_reprocess')).all();assert len(tasks)==1 and tasks[0].status=='done'
        assert len(db.scalars(select(StreamReprocessRequest)).all())==1


def test_cancellation_stale_request_period_and_disabled_stream(client):
    row,_,batch=setup(client);path='/streams/'+row['id']+'/reprocess'
    assert client.post(path,json=request_body(batch,version=2)).status_code==409
    assert client.post(path,json=request_body(batch,start='2020-01-01',end='2020-01-01')).status_code==422
    request=client.post(path,json=request_body(batch)).json();action='/streams/reprocess-requests/'+request['id']
    assert client.patch(action,json={'version':2,'action':'cancel'}).status_code==409
    assert client.patch(action,json={'version':1,'action':'cancel'}).status_code==200
    assert client.patch(action,json={'version':2,'action':'verify','evidence_batch_id':batch}).status_code==422
    assert client.put('/streams/'+row['id'],json=config(version=1,active=False)).status_code==200
    assert client.post(path,json=request_body(batch,version=2,idempotency_key='request-002')).status_code==422


def test_configuration_change_and_unrelated_source_cannot_verify(client):
    row,payload,batch=setup(client);request=client.post('/streams/'+row['id']+'/reprocess',json=request_body(batch)).json()
    other={**payload,'source_key':'unrelated-source'};other_id=client.post('/ledger/import',json=other).json()['id']
    assert client.patch('/streams/reprocess-requests/'+request['id'],json={'version':1,'action':'verify','evidence_batch_id':other_id}).status_code in {409,422}
    payload['rows'][0]['amount']='102.00';payload['control_total']='72.00';client.post('/ledger/import',json=payload)
    assert client.put('/streams/'+row['id'],json=config(version=1,interval_minutes=120)).status_code==200
    assert client.patch('/streams/reprocess-requests/'+request['id'],json={'version':1,'action':'verify','evidence_batch_id':batch}).status_code==409


def test_tenant_account_system_and_exact_registered_name_binding(client):
    login(client)
    account=client.post('/integration-accounts',json={'system':'wb','name':'main','secret_ref':'secret://fixture/wb'}).json()
    external=config(template_key='wb.finance',account_scope=account['id'])
    assert client.post('/streams',json={**external,'import_stream':'finance:WB:other-cabinet'}).status_code==422
    assert client.post('/streams',json=external).status_code==201
    assert client.post('/streams',json={**external,'template_key':'ozon.finance','import_stream':'finance:Ozon:main'}).status_code==422
    with Session(app.state.engine) as db:
        foreign=IntegrationAccount(tenant_id='foreign',system='wb',name='foreign',secret_ref='secret://fixture/foreign',scopes=[]);db.add(foreign);db.commit();identity=foreign.id
    assert client.post('/streams',json=config(template_key='wb.cards',account_scope=identity,import_stream=None)).status_code==404
    with Session(app.state.engine) as db:
        stream=StreamDefinition(tenant_id='foreign',template_key='local.finance',account_scope='local',name='Чужой поток',import_stream='finance:WB:main');db.add(stream);db.commit();identity=stream.id
    assert client.get('/streams/'+identity+'/batches').status_code==404
    assert all(row['id']!=identity for row in client.get('/streams').json())


def test_request_rollback_when_task_creation_fails(client,monkeypatch):
    row,_,batch=setup(client)
    def fail(*args,**kwargs):raise RuntimeError('task creation failed')
    monkeypatch.setattr('apps.api.domains.streams.exception_task',fail)
    with pytest.raises(RuntimeError):client.post('/streams/'+row['id']+'/reprocess',json=request_body(batch))
    with Session(app.state.engine) as db:assert not db.scalars(select(StreamReprocessRequest)).all()


def test_local_catalog_new_batch_same_logical_source_is_proof(client):
    login(client)
    payload={'source_key':'file-source','csv_text':'code;name;category;price;cost\nSTREAM-1;Товар импорта;Тест;100;50','mapping':{'code':'code','name':'name','category':'category','price':'price','cost':'cost'},'dry_run':False}
    assert client.post('/catalog-import',json=payload).status_code==200
    stream=client.post('/streams',json=config(template_key='local.catalog',name='CSV каталога',import_stream='catalog:csv')).json()
    baseline=client.get('/streams/'+stream['id']+'/batches').json()[0]['id']
    request=client.post('/streams/'+stream['id']+'/reprocess',json=request_body(baseline,start=None,end=None)).json()
    payload['csv_text']+='\nSTREAM-2;Новый товар;Тест;120;70'
    assert client.post('/catalog-import',json=payload).status_code==200
    evidence=next(row['id'] for row in client.get('/streams/'+stream['id']+'/batches').json() if row['id']!=baseline)
    verified=client.patch('/streams/reprocess-requests/'+request['id'],json={'version':1,'action':'verify','evidence_batch_id':evidence})
    assert verified.status_code==200 and verified.json()['status']=='verified'


def test_batch_checkpoint_requires_linked_same_tenant_stream(client):
    row,_,batch=setup(client)
    assert client.put('/streams/'+row['id']+'/checkpoint',json=checkpoint(cursor_kind='batch',cursor_value=batch)).status_code==200
    with Session(app.state.engine) as db:
        foreign=ImportBatch(tenant_id='foreign',stream='finance:WB:main',source_key='foreign',payload_hash='foreign',payload={},row_count=0);db.add(foreign);db.commit();identity=foreign.id
    assert client.put('/streams/'+row['id']+'/checkpoint',json=checkpoint(version=1,cursor_kind='batch',cursor_value=identity)).status_code==404


def test_older_changed_revision_and_foreign_request_evidence_cannot_close(client):
    row,_,batch=setup(client)
    request=client.post('/streams/'+row['id']+'/reprocess',json=request_body(batch)).json()
    with Session(app.state.engine) as db:
        recorded=db.get(StreamReprocessRequest,request['id'])
        imported=db.get(ImportBatch,batch);imported.revision=2;imported.payload_hash='different-content';imported.updated_at=recorded.created_at-timedelta(hours=1)
        foreign=ImportBatch(tenant_id='foreign',stream='finance:WB:main',source_key='foreign',payload_hash='different',payload={},row_count=0);db.add(foreign);db.commit();identity=foreign.id
    assert client.patch('/streams/reprocess-requests/'+request['id'],json={'version':1,'action':'verify','evidence_batch_id':batch}).status_code==409
    assert client.patch('/streams/reprocess-requests/'+request['id'],json={'version':1,'action':'verify','evidence_batch_id':identity}).status_code==404
    assert client.post('/streams/'+row['id']+'/reprocess',json=request_body(identity,idempotency_key='request-foreign')).status_code==404
    with Session(app.state.engine) as db:
        assert db.get(StreamReprocessRequest,request['id']).status=='pending'
        assert len(db.scalars(select(StreamReprocessRequest)).all())==1
