"""Native disposable schemas; independent policy preparation only."""
import os
from uuid import uuid4
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import create_engine,text,select,func
from sqlalchemy.orm import Session
from sqlalchemy.exc import DatabaseError
from alembic.operations import Operations
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from apps.api.access_policy_models import AccessPolicy as Policy,AccessPolicyEvidence as Evidence
from apps.api.workspace_models import Employee
from apps.api.services import access_policy as pure,access_policy_runtime as service
from scripts.migration_templates import access_policies as ddl
from tests.test_access_policy_preparation import actor,body,config,policy_metadata

@pytest.fixture
def native():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:pytest.skip('Native TEST_DATABASE_URL not configured')
    schema='access_policy_test_'+uuid4().hex;admin=create_engine(url)
    with admin.begin() as connection:connection.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        Employee.__table__.create(engine)
        from apps.api.role_policy_models import RolePolicy
        RolePolicy.__table__.create(engine)
        from apps.api.local_account_models import LocalAccount
        from apps.api.models import OIDCSession
        LocalAccount.__table__.create(engine)
        OIDCSession.__table__.create(engine)
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):ddl.upgrade()
        yield engine
    finally:
        engine.dispose();assert schema.startswith('access_policy_test_') and len(schema)==len('access_policy_test_')+32
        with admin.begin() as connection:connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
def save(engine,payload=None,subject='buyer-subject'):
    with Session(engine) as db:
        row,_=service.save(db,actor(),pure.subject_hash(subject),service.Input.model_validate(payload or body(subject)));db.commit();return row.id

def test_native_schema_guards_and_populated_downgrade(native):
    with native.connect() as connection:
        context=MigrationContext.configure(connection,opts={'include_object':lambda obj,name,kind,_r,_c:(name if kind=='table' else getattr(getattr(obj,'table',None),'name','')) in policy_metadata().tables})
        assert compare_metadata(context,policy_metadata())==[]
    save(native)
    for statement in ('UPDATE access_policy_evidence SET version=version','DELETE FROM access_policy_evidence'):
        with pytest.raises(DatabaseError):
            with native.begin() as connection:connection.execute(text(statement))
    with pytest.raises(RuntimeError):
        with native.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):ddl.downgrade()

def test_native_two_initial_writers_no_uuid_consumption(native):
    barrier=Barrier(2)
    def attempt(_):
        with Session(native) as db:
            db.execute(text("SET LOCAL lock_timeout='3s'"));barrier.wait(timeout=5)
            try:service.save(db,actor(),pure.subject_hash('buyer-subject'),service.Input.model_validate(body()));db.commit();return 200
            except service.HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,range(2)))
    assert sorted(results)==[200,409]
    with Session(native) as db:
        assert db.scalar(select(func.count()).select_from(Policy))==1
        assert db.scalar(select(func.count()).select_from(Evidence))==1

def test_native_management_revocation_serialized_and_rechecked(native,monkeypatch):
    save(native,body('administrator'),'administrator')
    original=service.source
    def check_source(*args,**kw):
        with pytest.raises(DatabaseError) as error:
            with native.begin() as writer:
                writer.execute(text("SET LOCAL lock_timeout='100ms'"));writer.execute(text("UPDATE access_policies SET version=version WHERE subject_hash=:subject"),{'subject':pure.subject_hash('administrator')})
        assert getattr(error.value.orig,'sqlstate',None)=='55P03'
        return original(*args,**kw)
    monkeypatch.setattr(service,'source',check_source);save(native)
    monkeypatch.setattr(service,'source',original)
    with Session(native) as db:
        other=actor(subject='other-admin')
        service.save(db,other,pure.subject_hash('administrator'),service.Input.model_validate(body('administrator',version=1,configuration=config(denies=['team.write']))));db.commit()
    with Session(native) as db:
        with pytest.raises(service.HTTPException) as error:service.save(db,actor(),pure.subject_hash('third'),service.Input.model_validate(body('third')))
        assert error.value.status_code==403;db.rollback()
        assert db.scalar(select(Policy.id).where(Policy.subject_hash==pure.subject_hash('third'))) is None
