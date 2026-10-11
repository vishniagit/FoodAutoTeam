from datetime import timedelta
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import DBAPIError
from apps.api.models import Base,Notification,now
from apps.api.workspace_models import OutboxEvent
from apps.api.queue_models import QueueDelivery,QueueSettings
from apps.api.domains.queue_health import router
from apps.api.services.queue_health import process_batch,begin_cycle,finish_cycle,health
from apps.api.security import actor


@pytest.fixture
def queue():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app=FastAPI();app.state.engine=engine;app.include_router(router)
    user={'id':'head','tenant_id':'one','roles':['head'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as c:yield c,engine,user
    engine.dispose()


def events(engine,poison=True):
    with Session(engine) as db:
        db.add(OutboxEvent(id='valid',tenant_id='one',event_type='sku.created',payload={'sku_id':'sku'}))
        if poison:db.add(OutboxEvent(id='poison',tenant_id='one',event_type='review.negative_received',payload={'email':'secret@example.test'}))
        db.add(OutboxEvent(id='foreign',tenant_id='two',event_type='private.event',payload={'private':'hidden'}))
        db.commit()


def handler(db,event):
    db.add(Notification(tenant_id=event.tenant_id,kind='test',object_ref=event.id,role='head',title='Delivered'))
    if event.id=='poison':raise ValueError('secret@example.test token=never-display')


def tick(engine,instant=None,callback=handler,limit=100):
    with Session(engine) as db:
        result=process_batch(db,callback,instant=instant,limit=limit);db.commit();return result


def test_poison_rolls_back_own_effects_and_valid_events_continue(queue):
    c,engine,_=queue;events(engine)
    result=tick(engine)
    assert result['processed']==2 and result['failed']==1
    with Session(engine) as db:
        assert db.get(OutboxEvent,'poison').processed_at is None
        assert db.get(OutboxEvent,'valid').processed_at is not None
        assert {row.object_ref for row in db.scalars(select(Notification))}=={'valid','foreign'}
        delivery=db.scalar(select(QueueDelivery).where(QueueDelivery.event_id=='poison'))
        assert delivery.attempts==1 and delivery.state=='retry' and delivery.last_error_code=='INVALID_EVENT'
    output=c.get('/queue-health').json()
    assert output['outbox']['pending']==1 and output['outbox']['retry']==1
    assert 'secret@example' not in str(output) and 'private.event' not in str(output)


def test_outer_transaction_rollback_preserves_atomic_delivery(queue):
    _,engine,_=queue;events(engine,poison=False)
    with Session(engine) as db:
        process_batch(db,handler);db.rollback()
    with Session(engine) as db:
        assert all(row.processed_at is None for row in db.scalars(select(OutboxEvent)))
        assert db.scalar(select(func.count()).select_from(Notification))==0
        assert db.scalar(select(func.count()).select_from(QueueDelivery))==0


def test_retry_backoff_limit_dead_letter_and_manual_requeue_cas(queue):
    c,engine,_=queue;events(engine)
    assert c.put('/queue-health/settings',json={'version':0,'max_attempts':2,'retry_seconds':5,'retry_cap_seconds':10,'max_requeues':1}).status_code==200
    instant=now();assert tick(engine,instant)['failed']==1
    assert tick(engine,instant+timedelta(seconds=4))['failed']==0
    assert tick(engine,instant+timedelta(seconds=5))['dead']==1
    assert tick(engine,instant+timedelta(days=1))['failed']==0
    dead=c.get('/queue-health').json()['outbox']['dead_letters'][0]
    body={'version':dead['version']+1,'idempotency_key':'retry-one','reason':'Source repaired'}
    assert c.post(f"/queue-health/deliveries/{dead['id']}/requeue",json=body).status_code==409
    body['version']=dead['version']
    result=c.post(f"/queue-health/deliveries/{dead['id']}/requeue",json=body)
    assert result.status_code==200,result.text
    duplicate=c.post(f"/queue-health/deliveries/{dead['id']}/requeue",json=body)
    assert duplicate.json()['unchanged']
    assert c.post(f"/queue-health/deliveries/{dead['id']}/requeue",json={**body,'reason':'Other reason'}).status_code==409
    tick(engine,now()+timedelta(seconds=20));tick(engine,now()+timedelta(seconds=30))
    dead=c.get('/queue-health').json()['outbox']['dead_letters'][0]
    assert dead['total_attempts']==4 and dead['requeues']==1
    assert c.post(f"/queue-health/deliveries/{dead['id']}/requeue",json={'version':dead['version'],
        'idempotency_key':'retry-two','reason':'Another repair'}).status_code==422


def test_heartbeat_unknown_running_success_failed_and_stale(queue):
    c,engine,_=queue;instant=now()
    assert c.get('/queue-health').json()['worker']['status']=='unknown'
    cycles=begin_cycle(engine,['one','two'],instant)
    with Session(engine) as db:assert health(db,'one',instant)['worker']['status']=='running'
    finish_cycle(engine,cycles,success=True,tenant_summaries={'one':{'processed':3,'payload':'secret'}},instant=instant+timedelta(seconds=1))
    with Session(engine) as db:
        fresh=health(db,'one',instant+timedelta(seconds=2));stale=health(db,'one',instant+timedelta(seconds=100))
        assert fresh['worker']['status']=='succeeded' and fresh['worker']['cycles'][0]['summary']=={'processed':3}
        assert stale['worker']['status']=='stale'
        assert health(db,'two',instant+timedelta(seconds=2))['worker']['cycles'][0]['summary']=={}
    cycles=begin_cycle(engine,['one'],instant+timedelta(seconds=101))
    finish_cycle(engine,cycles,success=False,error=RuntimeError('token=secret'),instant=instant+timedelta(seconds=102))
    with Session(engine) as db:
        latest=health(db,'one',instant+timedelta(seconds=103))
        assert latest['worker']['status']=='failed' and latest['worker']['latest_error_code']=='HANDLER_ERROR'
        assert 'token' not in str(latest)


def test_batch_cap_settings_versions_and_tenant_permissions(queue):
    c,engine,user=queue
    with Session(engine) as db:
        for i in range(120):db.add(OutboxEvent(tenant_id='one',event_type='sku.created',payload={'i':i}))
        db.commit()
    assert tick(engine,limit=1000)['processed']==100
    config=c.put('/queue-health/settings',json={'version':0,'batch_size':3}).json()
    assert config['version']==1
    assert c.put('/queue-health/settings',json={'version':0,'batch_size':3}).status_code==409
    assert tick(engine)['processed']==3
    assert c.put('/queue-health/settings',json={'version':1,'max_attempts':11}).status_code==422
    user['tenant_id']='two'
    assert c.get('/queue-health').json()['outbox']['pending']==0
    user['roles']=['buyer']
    assert c.get('/queue-health').status_code==403
    assert c.put('/queue-health/settings',json={'version':0}).status_code==403


def test_deadletter_tenant_scope_and_http_detail_is_not_exposed(queue):
    c,engine,user=queue;events(engine)
    def invalid(db,event):raise HTTPException(422,'phone +7-999-111-22-33 secret=abc')
    c.put('/queue-health/settings',json={'version':0,'max_attempts':1})
    tick(engine,callback=invalid)
    dead=c.get('/queue-health').json()['outbox']['dead_letters'][0]
    assert dead['error_code']=='DOMAIN_VALIDATION'
    user['tenant_id']='two'
    assert c.post(f"/queue-health/deliveries/{dead['id']}/requeue",json={'version':dead['version'],
        'idempotency_key':'other-tenant','reason':'Not owned'}).status_code==404


def test_database_constraint_poison_rolls_back_savepoint_without_blocking_next_event(queue):
    _,engine,_=queue;events(engine)
    with Session(engine) as db:
        db.get(OutboxEvent,'valid').created_at=now()-timedelta(minutes=2)
        db.get(OutboxEvent,'poison').created_at=now()-timedelta(minutes=1)
        db.commit()
    def constraint_failure(db,event):
        handler_without_failure=lambda:db.add(Notification(tenant_id=event.tenant_id,kind='test',
            object_ref='valid' if event.id=='poison' else event.id,role='head',title='Processed'))
        handler_without_failure()
    result=tick(engine,callback=constraint_failure)
    assert result['processed']==2 and result['failed']==1
    with Session(engine) as db:
        failure=db.scalar(select(QueueDelivery).where(QueueDelivery.event_id=='poison'))
        assert failure.last_error_code=='DATA_CONFLICT'
        assert db.get(OutboxEvent,'poison').processed_at is None


def test_lost_database_connection_aborts_batch_without_recording_false_delivery(queue):
    _,engine,_=queue;events(engine)
    def lost_connection(db,event):
        if event.id=='poison':raise DBAPIError('hidden SQL',{'token':'secret'},Exception('private'),connection_invalidated=True)
        handler(db,event)
    with pytest.raises(DBAPIError):tick(engine,callback=lost_connection)
    with Session(engine) as db:
        assert all(row.processed_at is None for row in db.scalars(select(OutboxEvent)))
        assert db.scalar(select(func.count()).select_from(Notification))==0


def test_malformed_event_type_is_redacted_in_queue_report(queue):
    c,engine,_=queue
    with Session(engine) as db:
        db.add(OutboxEvent(tenant_id='one',event_type='user@example.test secret=token',payload={}))
        db.commit()
    response=c.get('/queue-health')
    assert response.json()['outbox']['by_type']=={'unclassified':1}
    assert 'user@example' not in response.text and 'secret=token' not in response.text


def test_worker_discovery_includes_configuration_only_tenant(queue):
    _,engine,_=queue
    with Session(engine) as db:
        db.add(QueueSettings(tenant_id='configuration-only'));db.commit()
    cycles=begin_cycle(engine)
    assert 'configuration-only' in cycles
    with Session(engine) as db:
        assert health(db,'configuration-only')['worker']['status']=='running'
        assert health(db,'truly-empty')['worker']['status']=='unknown'


@pytest.mark.parametrize('invalid',[True,1.0,'1'])
def test_queue_versions_and_settings_require_json_integers(queue,invalid):
    c,_,_=queue
    assert c.put('/queue-health/settings',json={'version':invalid}).status_code==422
    assert c.put('/queue-health/settings',json={'version':0,'max_attempts':invalid}).status_code==422
    assert c.post('/queue-health/deliveries/not-found/requeue',json={'version':invalid,
        'idempotency_key':'strict-version','reason':'Retry investigation'}).status_code==422
