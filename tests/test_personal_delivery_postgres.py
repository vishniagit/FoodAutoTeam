from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
"""Post-collection isolated v58 preparation proof. No current app registration."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import os
from threading import Barrier
from uuid import uuid4
import pytest
from sqlalchemy import create_engine,select,update,delete,text
from sqlalchemy.orm import Session
from sqlalchemy.exc import DatabaseError
from apps.api.models import Base,Task,Notification
from apps.api.workspace_models import Employee
from apps.api.role_policy_models import RolePolicy
from apps.api.local_account_models import LocalAccount
from apps.api.models import OIDCSession
from apps.api.access_policy_models import AccessPolicy,AccessPolicyEvidence
from apps.api.personal_delivery_models import PersonalDeliveryPolicy as Policy,PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from apps.api.services import personal_delivery as service
from scripts.migration_templates import personal_delivery as template

@pytest.fixture
def engine():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('Owned PostgreSQL session not configured')
    schema='personal_delivery_prep_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text('CREATE SCHEMA '+schema))
    engine=create_engine(url,connect_args={'options':'-csearch_path='+schema})
    try:
        Base.metadata.create_all(engine,tables=[Employee.__table__,Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__,Notification.__table__,AccessPolicy.__table__,AccessPolicyEvidence.__table__,RolePolicy.__table__,LocalAccount.__table__,OIDCSession.__table__])
        with engine.begin() as connection:template.upgrade(connection)
        yield engine
    finally:
        engine.dispose()
        assert schema.startswith('personal_delivery_prep_') and len(schema)==len('personal_delivery_prep_')+32
        with admin.begin() as connection:connection.execute(text('DROP SCHEMA '+schema+' CASCADE'))
        admin.dispose()

def setup(db,identity):
    user={'id':'subject-'+identity,'tenant_id':'tenant','roles':['buyer'],'demo':False};at=datetime.now(timezone.utc)
    db.add(Employee(id=identity,tenant_id='tenant',subject=user['id'],name='Synthetic distinct employee',roles=['buyer'],active=True,version=1))
    db.add(Task(id='task-'+identity,tenant_id='tenant',title='Synthetic operational task',role='buyer',source='stock_low',status='open',assignee_id=identity,due_at=at-timedelta(days=1),version=1))
    db.add(Notification(id='notice-'+identity,tenant_id='tenant',kind='task.overdue',object_ref='task-'+identity,role='buyer',title='PRIVATE_SOURCE_'+identity,created_at=at,updated_at=at))
    db.flush()
    body=service.Configure(version=0,enabled=True,kinds=['task.overdue'],timezone='Europe/Moscow',delay_minutes=0,idempotency_key=uuid4())
    result=service.configure(db,user,body);db.commit();return user,result

def test_native_fresh_access_deny_cancels_personal_source(engine):
    from apps.api.services import access_policy_runtime as access
    from apps.api.services.access_policy import subject_hash
    with Session(engine) as db:
        user,_=setup(db,'revoked');assert service.tick(db)['created']==1;db.commit()
        request=access.Input(version=0,identity_source={'kind':'manual_verified_subject','subject':user['id']},configuration={'denies':['notifications.read'],'brands':{'mode':'all'},'categories':{'mode':'all'}},source_ref='Manual policy',source_note='Synthetic revocation',idempotency_key=uuid4())
        access.save(db,{'id':'verified-admin','tenant_id':'tenant','roles':['admin']},subject_hash(user['id']),request);db.commit()
        assert service.tick(db)['cancelled']==1;db.commit()
        assert db.scalar(select(Delivery.state))=='cancelled'

def test_worker_holds_absent_access_policy_lease_until_transaction_end(engine):
    from hashlib import sha256
    from apps.api.services.access_policy import subject_hash
    with Session(engine) as db:user,_=setup(db,'leased')
    key=int.from_bytes(sha256(('access-policy:tenant:'+subject_hash(user['id'])).encode()).digest()[:8],signed=True)
    with Session(engine) as worker,Session(engine) as changer:
        policy=worker.scalar(select(Policy).where(Policy.employee_id=='leased').with_for_update())
        assert service.worker_actor(worker,policy,True) is not None
        # Even an INSERT of the first access policy uses this same advisory key.
        assert changer.scalar(text('SELECT pg_try_advisory_xact_lock(:key)'),{'key':key}) is False
        changer.rollback();worker.commit()
        assert changer.scalar(text('SELECT pg_try_advisory_xact_lock(:key)'),{'key':key}) is True

def test_two_workers_single_delivery_and_metadata_event_native(engine):
    with Session(engine) as db:setup(db,'one')
    barrier=Barrier(2)
    def work(_):
        with Session(engine) as db:
            barrier.wait();result=service.tick(db);db.commit();return result['created']
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(work,range(2)))==1
    with Session(engine) as db:
        assert len(db.scalars(select(Delivery)).all())==1
        events=db.scalars(select(Event)).all();assert len(events)==2
        assert 'PRIVATE_SOURCE' not in str([event.snapshot for event in events])
        assert db.get(Notification,'notice-one').read_at is None

def test_config_cas_two_workers_and_current_employee_role_revoke(engine):
    with Session(engine) as db:user,_=setup(db,'one')
    barrier=Barrier(2)
    def configure(_):
        with Session(engine) as db:
            barrier.wait()
            body=service.Configure(version=1,enabled=True,kinds=['task.overdue'],timezone='UTC',delay_minutes=0,idempotency_key=uuid4())
            try:result=service.configure(db,user,body);db.commit();return result['snapshot']['version']
            except Exception as error:db.rollback();return getattr(error,'status_code',type(error).__name__)
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(configure,range(2)))==[2,409]
    with Session(engine) as db:assert service.tick(db)['created']==1;db.commit()
    with engine.begin() as connection:connection.execute(update(Employee).where(Employee.id=='one').values(roles=['finance'],version=2))
    with Session(engine) as db:
        assert service.tick(db)['cancelled']==1;db.commit()
        assert db.scalar(select(Delivery.state))=='cancelled'

def test_native_sql_event_guards_and_template_populated_downgrade(engine):
    with Session(engine) as db:setup(db,'one')
    for statement in (update(Event).values(snapshot_hash='0'*64),delete(Event)):
        with engine.connect() as connection:
            with pytest.raises(DatabaseError):connection.execute(statement)
            connection.rollback()
    with engine.begin() as connection:
        with pytest.raises(RuntimeError,match='prevent downgrade'):template.downgrade(connection)
    with Session(engine) as db:assert db.scalar(select(Policy.version))==1

def test_transition_budget_continuation_does_not_skip_unprocessed_native(engine,monkeypatch):
    """Current prep regression, expected to expose known continuation bug."""
    with Session(engine) as db:
        for identity in ('one','two','three'):setup(db,identity)
        ordered=db.scalars(select(Policy.id).order_by(Policy.id)).all()
    monkeypatch.setattr(service,'MAX_RECIPIENTS',2)
    monkeypatch.setattr(service,'MAX_TRANSITIONS',1)
    with Session(engine) as db:
        report=service.tick(db);db.commit()
        assert report['created']==1 and report['transition_budget_reached']
        assert report['next_policy_id']==ordered[0] and report['resume_current_policy']
    with Session(engine) as db:
        second=service.tick(db,resume_id=report['next_policy_id']);db.commit()
        assert second['created']==1 and second['next_policy_id']==ordered[1]

def test_standalone_template_empty_roundtrip_leaves_existing_shared_tables(engine):
    with engine.begin() as connection:template.downgrade(connection);template.upgrade(connection)
    with Session(engine) as db:
        assert db.scalar(select(Employee.id)) is None and db.scalar(select(Policy.id)) is None
    assert {Policy.__tablename__,Delivery.__tablename__,Event.__tablename__}==set(template.TABLES)
