from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,update,delete,event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import DatabaseError
from apps.api import security
from apps.api.models import Base,Task,Notification
from apps.api.workspace_models import Employee
from apps.api.role_policy_models import RolePolicy
from apps.api.local_account_models import LocalAccount
from apps.api.models import OIDCSession
from apps.api.access_policy_models import AccessPolicy,AccessPolicyEvidence
from apps.api.personal_delivery_models import PersonalDeliveryBase,PersonalDeliveryPolicy as Policy,PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from apps.api.domains import personal_delivery as domain
from apps.api.services import personal_delivery as service

ROOT='/personal-delivery'
AT=datetime(2026,10,6,12,tzinfo=timezone.utc)

def body(**changes):return {'version':0,'enabled':True,'kinds':['task.overdue'],'timezone':'Europe/Moscow','quiet_start':None,'quiet_end':None,'delay_minutes':0,'include_unassigned':False,'idempotency_key':str(uuid4()),**changes}

def seed(db):
    for identity,subject,roles in [('one','subject-one',['buyer']),('two','subject-two',['buyer']),('finance','subject-finance',['finance'])]:db.add(Employee(id=identity,tenant_id='tenant',subject=subject,name='Never infer identity',roles=roles,active=True,version=1))
    db.add(Task(id='task',tenant_id='tenant',title='Registered operational task',role='buyer',assignee_id='one',source='stock_low',due_at=AT-timedelta(days=1),version=1,status='open'))
    db.add(Notification(id='notice',tenant_id='tenant',kind='task.overdue',object_ref='task',role='buyer',title='Private assigned source',created_at=AT-timedelta(days=1),updated_at=AT-timedelta(days=1)))
    db.commit()

@pytest.fixture
def fixture(monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine,tables=[Employee.__table__,Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__,Notification.__table__,AccessPolicy.__table__,AccessPolicyEvidence.__table__,RolePolicy.__table__,LocalAccount.__table__,OIDCSession.__table__]);PersonalDeliveryBase.metadata.create_all(engine,tables=[PersonalDeliveryBase.metadata.tables[name] for name in ('personal_delivery_policies','personal_deliveries','personal_delivery_events')])
    with Session(engine) as db:seed(db)
    user={'id':'subject-one','tenant_id':'tenant','roles':['buyer'],'demo':False}
    app=FastAPI();app.state.engine=engine;app.include_router(domain.router);app.dependency_overrides[security.actor]=lambda:user
    monkeypatch.setattr(service,'now',lambda:AT)
    from apps.api.domains import paged_lists
    monkeypatch.setattr(paged_lists,'now',lambda:AT)
    with TestClient(app) as client:yield engine,client,user
    engine.dispose()

def configure(client,**changes):
    response=client.put(ROOT+'/policy',json=body(**changes));assert response.status_code==200,response.text
    return response.json()

def tick(engine,**kwargs):
    with Session(engine) as db:value=service.tick(db,AT,**kwargs);db.commit();return value

def access_change(engine,subject,**changes):
    from apps.api.services import access_policy_runtime as access
    from apps.api.services.access_policy import subject_hash
    config={'grants':[],'denies':[],'blocked':False,'brands':{'mode':'all'},'categories':{'mode':'all'},**changes}
    admin={'id':'verified-admin','tenant_id':'tenant','roles':['admin']}
    with Session(engine) as db:
        request=access.Input(version=0,identity_source={'kind':'manual_verified_subject','subject':subject},configuration=config,source_ref='Manual policy',source_note='Explicit policy review',idempotency_key=uuid4())
        access.save(db,admin,subject_hash(subject),request);db.commit()

@pytest.mark.parametrize('changes',[
    {'blocked':True},
    {'denies':['notifications.read']},
    {'brands':{'mode':'allowlist','values':['Allowed']}},
])
def test_worker_fresh_access_revocation_cancels_before_title_projection(fixture,changes):
    engine,client,_=fixture;configure(client);assert tick(engine)['created']==1
    access_change(engine,'subject-one',**changes)
    statements=[]
    def observe(connection,cursor,statement,parameters,context,executemany):statements.append(statement)
    event.listen(engine,'before_cursor_execute',observe)
    try:assert tick(engine)['cancelled']==1
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert not any('notifications.title' in statement for statement in statements)
    with Session(engine) as db:assert db.scalar(select(Delivery.state))=='cancelled'

def test_worker_fresh_finance_deny_filters_private_source(fixture):
    engine,client,user=fixture;user['id']='subject-finance';user['roles']=['finance'];configure(client)
    with Session(engine) as db:
        db.execute(update(Task).where(Task.id=='task').values(role='finance',source='finance_payout_mismatch',assignee_id='finance'))
        db.execute(update(Notification).where(Notification.id=='notice').values(role='finance'));db.commit()
    access_change(engine,'subject-finance',denies=['finance.read'])
    assert tick(engine)['created']==0

def test_worker_corrupt_access_policy_never_falls_back_to_seed(fixture):
    engine,client,_=fixture;configure(client);assert tick(engine)['created']==1
    access_change(engine,'subject-one')
    with Session(engine) as db:db.execute(update(AccessPolicy).values(configuration_hash='0'*64));db.commit()
    assert tick(engine)['cancelled']==1

def test_default_disabled_explicit_optin_self_identity_and_no_shared_ack(fixture):
    engine,client,user=fixture
    assert {Policy.__tablename__,Delivery.__tablename__,Event.__tablename__}=={'personal_delivery_policies','personal_deliveries','personal_delivery_events'}
    assert client.get(ROOT+'/policy').json()['enabled'] is False
    assert tick(engine)['created']==0
    configure(client);assert tick(engine)['created']==1 and tick(engine)['created']==0
    queue=client.get(ROOT+'/queue').json();assert queue['limit']==25 and queue['items'][0]['title']=='Private assigned source'
    with Session(engine) as db:assert db.get(Notification,'notice').read_at is None
    user['id']='subject-two'
    assert client.get(ROOT+'/queue').json()['items']==[]
    assert client.get(ROOT+'/queue/'+queue['items'][0]['id']).status_code==404
    user.update(id='other-admin',roles=['admin']);assert client.get(ROOT+'/queue').status_code==403
    user.update(id='subject-one',roles=['buyer'],demo=True);assert client.get(ROOT+'/policy').status_code==403

def test_policy_cas_uuid_exact_replay_and_different_payload(fixture):
    engine,client,_=fixture;request=body();first=client.put(ROOT+'/policy',json=request)
    assert first.status_code==200 and client.put(ROOT+'/policy',json=request).json()['id']==first.json()['id']
    assert client.put(ROOT+'/policy',json={**request,'enabled':False}).status_code==409
    assert client.put(ROOT+'/policy',json=body(version=0)).status_code==409
    configure(client,version=1,enabled=False)
    with Session(engine) as db:assert db.scalar(select(Policy.version))==2 and len(db.scalars(select(Event)).all())==2

@pytest.mark.parametrize('change',[{'version':True},{'enabled':1},{'delay_minutes':True},{'kinds':['digest.daily']},{'kinds':['task.overdue']*2},{'timezone':'not/a/zone'},{'quiet_start':'22:00'},{'quiet_start':'22:00','quiet_end':'22:00'},{'extra':True}])
def test_strict_settings_fail_before_write(fixture,change):
    engine,client,_=fixture
    assert client.put(ROOT+'/policy',json=body(**change)).status_code==422
    with Session(engine) as db:assert db.scalar(select(Policy.id)) is None

def test_current_roles_intersect_session_and_frozen_optin_no_grants(fixture):
    engine,client,user=fixture;user['roles']=['buyer','finance'];configure(client)
    assert client.get(ROOT+'/policy').json()['effective_roles']==['buyer']
    with engine.begin() as connection:connection.execute(update(Employee).where(Employee.id=='one').values(roles=['finance'],version=2))
    assert client.get(ROOT+'/policy').json()['effective_roles']==[]
    assert tick(engine)['created']==0
    user['roles']=['buyer'];assert client.get(ROOT+'/queue').status_code==403

def test_deactivation_disable_resolution_and_source_change_cancel_with_textfree_events(fixture):
    engine,client,_=fixture;configure(client);tick(engine)
    with engine.begin() as connection:connection.execute(update(Notification).where(Notification.id=='notice').values(title='Changed current source',updated_at=AT))
    assert client.get(ROOT+'/queue').json()['items'][0]['title'] is None
    counts=tick(engine);assert counts['cancelled']==1 and counts['created']==1
    configure(client,version=1,enabled=False);assert tick(engine)['cancelled']==1
    with Session(engine) as db:
        assert 'Private assigned source' not in str([row.snapshot for row in db.scalars(select(Event))])
        assert 'Changed current source' not in str([row.snapshot for row in db.scalars(select(Event))])
    configure(client,version=2)
    with engine.begin() as connection:connection.execute(update(Employee).where(Employee.id=='one').values(active=False,version=2))
    assert client.get(ROOT+'/queue').status_code==403

def test_unassigned_requires_optin_and_exact_employee_assignment(fixture):
    engine,client,_=fixture;configure(client)
    with engine.begin() as connection:connection.execute(update(Task).where(Task.id=='task').values(assignee_id=None,version=2))
    assert tick(engine)['created']==0
    configure(client,version=1,include_unassigned=True);assert tick(engine)['created']==1
    with engine.begin() as connection:connection.execute(update(Task).where(Task.id=='task').values(assignee_id='two',version=3))
    assert tick(engine)['cancelled']==1 and tick(engine)['created']==0

def test_unclassified_and_financial_sources_are_unavailable_before_title_projection(fixture):
    engine,client,_=fixture;configure(client)
    with engine.begin() as connection:connection.execute(update(Task).where(Task.id=='task').values(source='finance_payout_mismatch'))
    statements=[]
    def seen(_,__,statement,*___):statements.append(statement)
    event.listen(engine,'before_cursor_execute',seen)
    try:assert tick(engine)['created']==0
    finally:event.remove(engine,'before_cursor_execute',seen)
    assert not any('notifications.title' in sql for sql in statements)
    with engine.begin() as connection:connection.execute(update(Task).where(Task.id=='task').values(source='manual'))
    assert tick(engine)['created']==0

def test_personal_read_cas_uuid_and_shared_acknowledgement_unchanged(fixture):
    engine,client,_=fixture;configure(client);tick(engine)
    item=client.get(ROOT+'/queue').json()['items'][0];request={'version':item['version'],'idempotency_key':str(uuid4())}
    assert client.post(ROOT+'/queue/'+item['id']+'/read',json={**request,'version':9}).status_code==409
    response=client.post(ROOT+'/queue/'+item['id']+'/read',json=request);assert response.status_code==200
    assert client.post(ROOT+'/queue/'+item['id']+'/read',json=request).json()['id']==response.json()['id']
    with Session(engine) as db:assert db.get(Notification,'notice').read_at is None and db.get(Delivery,item['id']).state=='read'
    with engine.connect() as connection:
        with pytest.raises(DatabaseError):connection.execute(delete(Event))
        connection.rollback()

def test_worker_atomic_rollback_before_delivery_event_commit(fixture,monkeypatch):
    engine,client,_=fixture;configure(client)
    original=service.append
    monkeypatch.setattr(service,'append',lambda *a,**kw:(_ for _ in ()).throw(RuntimeError('rollback proof')))
    with Session(engine) as db:
        with pytest.raises(RuntimeError):service.tick(db,AT)
        db.rollback()
    with Session(engine) as db:assert db.scalar(select(Delivery.id)) is None and len(db.scalars(select(Event)).all())==1
    monkeypatch.setattr(service,'append',original);assert tick(engine)['created']==1

def test_delay_and_overnight_quiet_observation_not_old_source_time(fixture):
    engine,client,_=fixture;configure(client,delay_minutes=60)
    assert tick(engine)['created']==1
    item=client.get(ROOT+'/queue').json()['items'][0]
    assert item['state']=='pending' and item['title'] is None and item['available_at']=='2026-10-06T13:00:00+00:00'
    with Session(engine) as db:assert service.tick(db,AT+timedelta(hours=1))['available']==1;db.commit()
    assert client.get(ROOT+'/queue').json()['items'][0]['title'] is None # test-clock remains noon

@pytest.mark.parametrize('at,expected',[(datetime(2026,3,29,0,30,tzinfo=timezone.utc),'2026-03-29T01:30:00+00:00'),(datetime(2026,10,25,0,30,tzinfo=timezone.utc),'2026-10-25T02:30:00+00:00')])
def test_quiet_dst_gap_and_fold_walk_utc(at,expected):
    policy=SimpleNamespace(timezone='Europe/Berlin',delay_minutes=0,quiet_start='01:00',quiet_end='03:30')
    assert service.ready_at(at,policy).isoformat()==expected


def test_actual_100_transition_budget_resumes_current_and_never_skips_recipients(fixture):
    engine,_,_=fixture
    with Session(engine) as db:
        for index in range(5):
            identity='budget-'+str(index);subject='subject-'+identity
            db.add(Employee(id=identity,tenant_id='tenant',subject=subject,name='Distinct recipient',roles=['buyer'],active=True,version=1))
            for number in range(26):
                key=identity+'-'+str(number)
                db.add(Task(id='task-'+key,tenant_id='tenant',title='Synthetic bounded task',role='buyer',source='stock_low',status='open',assignee_id=identity,due_at=AT-timedelta(minutes=1),version=1))
                db.add(Notification(id='notice-'+key,tenant_id='tenant',kind='task.overdue',object_ref='task-'+key,role='buyer',title='Synthetic personal notice',created_at=AT,updated_at=AT))
            db.flush()
            service.configure(db,{'id':subject,'tenant_id':'tenant','roles':['buyer'],'demo':False},service.Configure(**body()))
        db.commit();ordered=db.scalars(select(Policy.id).order_by(Policy.id)).all()
    first=tick(engine)
    assert first['created']==100 and first['transition_budget_reached']
    assert first['next_policy_id']==ordered[3] and first['resume_current_policy']
    second=tick(engine,resume_id=first['next_policy_id'])
    assert second['created']==26 and second['next_policy_id'] is None
    assert tick(engine)['created']==4
    with Session(engine) as db:assert len(db.scalars(select(Delivery)).all())==130


def test_current_policy_head_mismatch_cannot_grant_title_or_overwrite(fixture):
    engine,client,_=fixture;configure(client);tick(engine)
    with engine.begin() as connection:connection.execute(update(Policy).values(delay_minutes=17))
    assert client.get(ROOT+'/policy').status_code==409
    assert client.put(ROOT+'/policy',json=body(version=1)).status_code==409
    assert client.get(ROOT+'/queue').json()['items'][0]['title'] is None
    assert tick(engine)['cancelled']==1


def test_sql_content_cap_hides_oversized_source_without_history_copy(fixture):
    engine,client,_=fixture;configure(client)
    with engine.begin() as connection:connection.execute(update(Notification).where(Notification.id=='notice').values(title='x'*10000))
    assert tick(engine)['created']==0
    with Session(engine) as db:assert db.scalar(select(Delivery.id)) is None


def test_registered_role_ack_does_not_acknowledge_personal_message(fixture):
    engine,client,_=fixture;configure(client)
    with engine.begin() as connection:connection.execute(update(Notification).where(Notification.id=='notice').values(read_at=AT,read_by='another-role-member',updated_at=AT))
    assert tick(engine)['created']==1
    assert client.get(ROOT+'/queue').json()['items'][0]['state']=='available'
    with Session(engine) as db:assert db.get(Notification,'notice').read_by=='another-role-member'


def test_future_due_or_future_notification_does_not_deliver_obsolete_overdue(fixture):
    engine,client,_=fixture;configure(client)
    with engine.begin() as connection:connection.execute(update(Task).where(Task.id=='task').values(due_at=AT+timedelta(days=1),version=2))
    assert tick(engine)['created']==0
    with engine.begin() as connection:
        connection.execute(update(Task).where(Task.id=='task').values(due_at=AT-timedelta(days=1),version=3))
        connection.execute(update(Notification).where(Notification.id=='notice').values(created_at=AT+timedelta(minutes=1)))
    assert tick(engine)['created']==0


def test_finance_revoke_redacts_queue_history_and_exact_replay_private_hashes(fixture):
    engine,client,user=fixture
    user['roles']=['buyer','finance']
    with engine.begin() as connection:
        connection.execute(update(Employee).where(Employee.id=='one').values(roles=['buyer','finance'],version=2))
        connection.execute(update(Task).where(Task.id=='task').values(source='finance_payout_mismatch',role='finance',version=2))
        connection.execute(update(Notification).where(Notification.id=='notice').values(role='finance',updated_at=AT))
    configure(client);assert tick(engine)['created']==1
    item=client.get(ROOT+'/queue').json()['items'][0]
    assert item['source_hash'] is not None
    request={'version':item['version'],'idempotency_key':str(uuid4())}
    assert client.post(ROOT+'/queue/'+item['id']+'/read',json=request).status_code==200
    with Session(engine) as db:financial_ids=db.scalars(select(Event.id).where(Event.financial==True)).all()
    with engine.begin() as connection:connection.execute(update(Employee).where(Employee.id=='one').values(roles=['buyer'],version=3))
    result=client.get(ROOT+'/queue').json()['items'][0]
    assert result['source_hash'] is None and result['title'] is None
    rows=client.get(ROOT+'/history').json()['items']
    assert all(row['snapshot_hash'] is None for row in rows if row['id'] in financial_ids)
    for identity in financial_ids:
        result=client.get(ROOT+'/history/'+identity).json()
        assert result['integrity']=='restricted' and result['snapshot'] is None and result['snapshot_hash'] is None
    assert client.post(ROOT+'/queue/'+item['id']+'/read',json=request).status_code==403
