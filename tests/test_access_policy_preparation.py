"""Independent declarations; no mounted actor or SKU endpoint changes."""
from datetime import datetime,timezone
from uuid import uuid4
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,update,text,event,inspect,MetaData
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from alembic.migration import MigrationContext
from alembic.operations import Operations
from apps.api import security
from apps.api.workspace_models import Employee
from apps.api.role_policy_models import RolePolicy
from apps.api.local_account_models import LocalAccount
from apps.api.models import OIDCSession
from apps.api.access_policy_models import AccessPolicy as Policy,AccessPolicyEvidence as Evidence
from apps.api.services import access_policy as pure,access_policy_runtime as service
from apps.api.domains import paged_lists
from scripts.migration_templates import access_policies as ddl

def policy_metadata():
    metadata=MetaData()
    for table in (Policy.__table__,Evidence.__table__,RolePolicy.__table__,LocalAccount.__table__,OIDCSession.__table__):table.to_metadata(metadata)
    return metadata

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
def config(**changes):return {'grants':[],'denies':[],'blocked':False,'brands':{'mode':'all'},'categories':{'mode':'all'},**changes}
def body(subject='buyer-subject',**changes):return {'version':0,'identity_source':{'kind':'manual_verified_subject','subject':subject},'configuration':config(),'source_ref':'Verified identity register 03','source_note':'Operator declared identity check','idempotency_key':str(uuid4()),**changes}
def actor(role='admin',subject='administrator',tenant='one'):return {'id':subject,'tenant_id':tenant,'roles':[role]}
def test_finite_permissions_deny_wins_and_ignores_supplied_permissions():
    user=actor('viewer');user['permissions']=['team.write'];c=pure.calculate(user,config(grants=['tasks.write','team.write'],denies=['team.write']),1)
    assert 'tasks.write' in c.permissions and 'team.write' not in c.permissions and c.roles=={'viewer'}
    assert pure.calculate(user).permissions==frozenset(security.PERMISSIONS['viewer'])
    assert not c.row_scope_active

@pytest.mark.parametrize('changes',[{'grants':['unknown']},{'denies':['team.write','team.write']},{'blocked':1},{'brands':{'mode':'allowlist','values':[' A']}},{'categories':{'mode':'all','allow_unknown':True}}])
def test_strict_finite_configuration(changes):
    with pytest.raises(ValueError):pure.Configuration.model_validate(config(**changes))

def test_exact_brand_category_and_unknown_and_server_context():
    c=pure.calculate(actor('buyer'),config(brands={'mode':'allowlist','values':['Alpha'],'allow_unknown':True},categories={'mode':'allowlist','values':['Food']}),1)
    assert pure.sku_allowed(c,'Alpha','Food') and pure.sku_allowed(c,None,'Food')
    assert not pure.sku_allowed(c,'alpha','Food') and not pure.sku_allowed(c,'Alpha',None) and not pure.sku_allowed(c,1,'Food')
    with pytest.raises(ValueError):pure.trusted({'roles':['admin']})
    with pytest.raises(PermissionError):pure.require_scope_capability(c,'unclassified_global')
    assert pure.require_scope_capability(c,'sku_scoped')

def test_sql_guards_and_populated_downgrade_only_own_tables(monkeypatch):
    engine=create_engine('sqlite://')
    with engine.begin() as connection:
        monkeypatch.setattr(ddl,'op',Operations(MigrationContext.configure(connection)));ddl.upgrade()
        assert set(inspect(connection).get_table_names())=={'access_policies','access_policy_evidence'}
        RolePolicy.__table__.create(connection)
        db=Session(bind=connection);saved,_=service.save(db,actor(),pure.subject_hash('buyer-subject'),service.Input.model_validate(body()));db.flush()
        for verb in ('UPDATE access_policy_evidence SET version=version','DELETE FROM access_policy_evidence'):
            with pytest.raises(Exception):
                with connection.begin_nested():connection.execute(text(verb))
        with pytest.raises(RuntimeError):ddl.downgrade()
        assert db.get(Evidence,saved.id) is not None
    engine.dispose()

def test_empty_downgrade(monkeypatch):
    engine=create_engine('sqlite://')
    with engine.begin() as connection:
        monkeypatch.setattr(ddl,'op',Operations(MigrationContext.configure(connection)));ddl.upgrade();ddl.downgrade();assert inspect(connection).get_table_names()==[]
    engine.dispose()

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    policy_metadata().create_all(engine);Employee.__table__.create(engine)
    user=actor();application=FastAPI();application.state.engine=engine;application.dependency_overrides[security.actor]=lambda:user
    with Session(engine) as db:
        db.add(Employee(id='staff',tenant_id='one',name='Staff',subject='staff-subject',roles=['admin'],active=True,version=1));db.commit()
    with TestClient(application) as client:yield client,engine,user
    engine.dispose()
