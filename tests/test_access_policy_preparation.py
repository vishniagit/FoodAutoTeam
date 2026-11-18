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
from apps.api.domains import access_policies as domain,paged_lists
from scripts.migration_templates import access_policies as ddl

def policy_metadata():
    metadata=MetaData()
    for table in (Policy.__table__,Evidence.__table__,RolePolicy.__table__,LocalAccount.__table__,OIDCSession.__table__):table.to_metadata(metadata)
    return metadata

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
def config(**changes):return {'grants':[],'denies':[],'blocked':False,'brands':{'mode':'all'},'categories':{'mode':'all'},**changes}
def body(subject='buyer-subject',**changes):return {'version':0,'identity_source':{'kind':'manual_verified_subject','subject':subject},'configuration':config(),'source_ref':'Verified identity register 03','source_note':'Operator declared identity check','idempotency_key':str(uuid4()),**changes}
def actor(role='admin',subject='administrator',tenant='one'):return {'id':subject,'tenant_id':tenant,'roles':[role]}
@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    policy_metadata().create_all(engine);Employee.__table__.create(engine)
    user=actor();application=FastAPI();application.state.engine=engine;application.include_router(domain.router);application.dependency_overrides[security.actor]=lambda:user
    with Session(engine) as db:
        db.add(Employee(id='staff',tenant_id='one',name='Staff',subject='staff-subject',roles=['admin'],active=True,version=1));db.commit()
    with TestClient(application) as client:yield client,engine,user
    engine.dispose()
def put(client,payload=None,subject='buyer-subject'):
    response=client.put('/access-policies/'+pure.subject_hash(subject),json=payload or body(subject));assert response.status_code==200,response.text;return response.json()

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

@pytest.mark.parametrize('role',[r for r in security.ROLES if r!='admin'])
def test_verified_admin_only_no_fake_authority(app,role):
    client,_,user=app;user['roles']=[role];user['permissions']=['team.write'];assert client.get('/access-policies/catalog').status_code==403
    assert client.put('/access-policies/'+pure.subject_hash('buyer-subject'),json=body()).status_code==403

def test_identity_employee_binding_not_role_and_manual_not_provider_proof(app):
    client,engine,_=app
    response=client.post('/access-policies/subject-reference',json={'identity_source':{'kind':'employee','employee_id':'staff','version':1}})
    assert response.status_code==200 and response.json()['subject_hash']==pure.subject_hash('staff-subject')
    saved=put(client,body('staff-subject',identity_source={'kind':'employee','employee_id':'staff','version':1}),'staff-subject')
    assert 'roles' not in saved['snapshot']['after']['identity_source']
    assert saved['snapshot']['after']['identity_source']['authority']=='linked_subject_only_not_employee_roles'
    with Session(engine) as db:
        c=service.resolve(db,actor('viewer','staff-subject'));assert c.roles=={'viewer'} and 'team.write' not in c.permissions
    manual=put(client);assert manual['snapshot']['after']['identity_source']['verification']=='operator_declared_not_identity_provider_proof'
    assert 'buyer-subject' not in str(manual) and manual['snapshot']['identity_hash_is_pseudonymous_not_anonymous']

@pytest.mark.parametrize('source,status',[({'kind':'employee','employee_id':'missing','version':1},404),({'kind':'employee','employee_id':'staff','version':2},409),({'kind':'manual_verified_subject','subject':'https://host/?token=secret'},422)])
def test_identity_failures_no_policy(app,source,status):
    client,engine,_=app;assert client.put('/access-policies/'+pure.subject_hash('buyer-subject'),json=body(identity_source=source)).status_code==status
    with Session(engine) as db:assert db.scalar(select(Policy.id)) is None

@pytest.mark.parametrize('configuration',[config(blocked=True),config(denies=['team.write'])])
def test_self_lockout_guard(app,configuration):
    client,engine,_=app;assert client.put('/access-policies/'+pure.subject_hash('administrator'),json=body('administrator',configuration=configuration)).status_code==422
    with Session(engine) as db:assert db.scalar(select(Policy.id)) is None

def test_replay_original_after_new_version_conflict_and_rights_recheck(app):
    client,engine,user=app;original=body();one=put(client,original);put(client,body(version=1,configuration=config(denies=['tasks.write'])))
    replay=put(client,original);assert replay['id']==one['id'] and replay['unchanged'] and replay['version']==1
    original['source_note']='Different declared source';assert client.put('/access-policies/'+pure.subject_hash('buyer-subject'),json=original).status_code==409
    user['roles']=['viewer'];assert client.get('/access-policies/evidence/'+one['id']).status_code==403
    user.update(actor(tenant='other'));assert client.get('/access-policies/evidence/'+one['id']).status_code==404
    with Session(engine) as db:assert len(db.scalars(select(Evidence)).all())==2

def test_cas_rollback_and_true_absence_only_legacy(app):
    client,engine,user=app;assert client.get('/access-policies/me').json()['policy_state']=='legacy_default';saved=put(client)
    assert client.put('/access-policies/'+pure.subject_hash('buyer-subject'),json=body()).status_code==409
    with Session(engine) as db:
        db.execute(update(Policy).values(configuration_hash='x'*64));db.commit()
    user['id']='buyer-subject';assert client.get('/access-policies/me').status_code==409
    with Session(engine) as db:assert db.get(Policy,saved['policy_id']).version==1

def test_oversized_current_and_exact_never_fallback(app):
    client,engine,user=app;saved=put(client)
    with Session(engine) as db:db.execute(update(Policy).values(configuration={'oversized':'x'*70000}));db.commit()
    user['id']='buyer-subject';assert client.get('/access-policies/me').status_code==409
    user.update(actor())
    with Session(engine) as db:db.execute(update(Evidence).values(snapshot={'oversized':'x'*140000}));db.commit()
    assert client.get('/access-policies/evidence/'+saved['id']).status_code==404

def test_history_metadata_sql_bounded_no_snapshot(app):
    client,engine,_=app
    for version in range(27):put(client,body(version=version))
    statements=[]
    def capture(conn,cursor,statement,parameters,context,many):statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    page=client.get('/access-policies/'+pure.subject_hash('buyer-subject')+'/history').json()
    event.remove(engine,'before_cursor_execute',capture)
    assert len(page['items'])==25 and page['has_more'] and all('snapshot' not in item and not item['integrity_checked'] for item in page['items'])
    metadata=[s for s in statements if 'LIMIT' in s and 'access_policy_evidence' in s];assert metadata and all('snapshot' not in s for s in metadata)
    tail=client.get('/access-policies/'+pure.subject_hash('buyer-subject')+'/history',params={'cursor':page['next_cursor']}).json();assert len(tail['items'])==2 and not tail['has_more']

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


def test_previous_evidence_hash_and_malformed_after_fail_closed(app):
    client,engine,_=app;first=put(client);second=put(client,body(version=1))
    with Session(engine) as db:
        db.execute(update(Evidence).where(Evidence.id==first['id']).values(snapshot={'after':[]}));db.commit()
    assert client.get('/access-policies/evidence/'+second['id']).status_code==409
    assert client.get('/access-policies/evidence/'+first['id']).status_code==409
    assert client.get('/access-policies/'+pure.subject_hash('buyer-subject')).status_code==409


def test_full_transaction_rollback_does_not_consume_uuid(app,monkeypatch):
    client,engine,_=app;payload=body();original=service.source
    def fail(*args,**kwargs):raise HTTPException(422,'Declared source rejected')
    monkeypatch.setattr(service,'source',fail)
    assert client.put('/access-policies/'+pure.subject_hash('buyer-subject'),json=payload).status_code==422
    with Session(engine) as db:assert db.scalar(select(Evidence.id)) is None and db.scalar(select(Policy.id)) is None
    monkeypatch.setattr(service,'source',original);assert not put(client,payload)['unchanged']


def test_reads_no_writes_and_revoked_management_effective_policy(app):
    client,engine,user=app;put(client,body('other-admin'),'other-admin')
    user['id']='other-admin';put(client,body('administrator',configuration=config(denies=['team.write'])),'administrator')
    user['id']='administrator';assert client.get('/access-policies/catalog').status_code==403
    before=[]
    with Session(engine) as db:before=[(row.id,row.version,row.head_hash) for row in db.scalars(select(Policy))]
    assert client.get('/access-policies/me').status_code==200
    with Session(engine) as db:assert before==[(row.id,row.version,row.head_hash) for row in db.scalars(select(Policy))]
