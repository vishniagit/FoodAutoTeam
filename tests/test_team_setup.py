import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import Task, Audit, now
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.services import local_auth
from apps.api.services.cash_ledger import can_payroll
from scripts.provision_local_admin import provision

PASSWORD = 'synthetic-member-password'


def test_external_login_cannot_impersonate_reserved_local_identity():
    from apps.api.security import claims_actor
    with pytest.raises(HTTPException) as error:
        claims_actor({'sub':'local:synthetic-account','tenant_id':'demo','realm_access':{'roles':['admin']}})
    assert error.value.status_code==403


def owner(client):
    with Session(app.state.engine) as db:
        data = provision(db, login='administrator', tenant='demo', hours=24, payroll=True); db.commit()
        token = local_auth.setup(db, data['token'], PASSWORD)
    client.cookies.set('slim_session', token)
    return token


def pending(client, **changes):
    response = client.post('/v2/team/setup/members', json={'id': str(uuid4()), 'name': 'Synthetic member',
        'login': 'synthetic.member', 'roles': ['buyer'], **changes})
    assert response.status_code == 201, response.text
    return response.json()


def token_of(link): return parse_qs(urlsplit(link['setup_path']).fragment)['setup'][0]


def task(role='buyer', tenant='demo', assignee_id=None):
    with Session(app.state.engine) as db:
        row = Task(tenant_id=tenant, title='Synthetic queued work', role=role, source='manual',
            status='open', priority='normal', due_at=now()+timedelta(days=1), assignee_id=assignee_id)
        db.add(row); db.commit(); return row.id


def test_public_roles_cannot_create_personal_logins_or_bind_owner(client):
    raw = owner(client)
    with Session(app.state.engine) as db: subject = 'local:' + db.scalar(select(LocalAccount.id))
    login(client, 'head')
    assert client.get('/v2/team/setup').json()['can_invite'] is False
    body={'name':'Synthetic member','login':'member','roles':['admin']}
    assert client.post('/v2/team/setup/members',json=body).status_code==403
    assert client.post('/v2/team/setup/self',json={'name':'Synthetic','roles':['admin']}).status_code==403
    assert client.post('/v2/team/setup/assign',json={}).status_code==403
    assert client.post('/employees',json={'name':'Synthetic owner','roles':['admin'],'subject':subject}).status_code==403
    client.cookies.set('slim_session',raw)
    assert client.get('/me').status_code==200


def test_invitation_activates_selected_roles_and_assigns_only_after_password(client):
    owner(client); queued=task(); finance=task('finance')
    link=pending(client)
    assert parse_qs(urlsplit(link['setup_path']).fragment)['login']==['synthetic.member']
    with Session(app.state.engine) as db:
        assert db.get(Task,queued).assignee_id is None
        member=db.get(Employee,link['id']); account=db.scalar(select(LocalAccount).where(LocalAccount.id==member.subject[6:]))
        assert account.roles==['buyer'] and account.password_hash is None
        assert account.setup_token_hash==hashlib.sha256(token_of(link).encode()).hexdigest()
    assert client.post('/v2/team/setup/assign',json={}).json()['assigned']==0
    response=client.post('/auth/local/setup',json={'token':token_of(link),'password':PASSWORD})
    assert response.status_code==200,response.text
    assert client.get('/me').json()['roles']==['buyer']
    assert client.get('/v2/team/setup').status_code==403
    assert client.get('/v2/finance/cash-ledger/dictionary').status_code==403
    with Session(app.state.engine) as db:
        assert db.get(Task,queued).assignee_id==link['id'] and db.get(Task,finance).assignee_id is None
        assert not can_payroll(db,{'id':member.subject,'tenant_id':'demo','demo':False})
        audit=json.dumps([a.detail for a in db.scalars(select(Audit))])
        assert PASSWORD not in audit and token_of(link) not in audit
    assert client.post('/auth/local/setup',json={'token':token_of(link),'password':PASSWORD}).status_code==400


def test_self_profile_keeps_administrator_and_distributes_once(client):
    owner(client); queued=task(); foreign=task(tenant='other')
    data=client.get('/v2/me/day').json()['team_setup']
    assert data['eligible_people']==0 and data['unassigned']>=1 and not data['has_profile']
    assert client.post('/v2/team/setup/self',json={'name':'Synthetic owner','roles':['buyer']}).status_code==422
    response=client.post('/v2/team/setup/self',json={'name':'Synthetic owner','roles':['admin','buyer']})
    assert response.status_code==201,response.text
    identity=response.json()['id']
    with Session(app.state.engine) as db:
        assert db.get(Task,queued).assignee_id==identity and db.get(Task,foreign).assignee_id is None
    assert client.post('/v2/team/setup/self',json={'name':'Synthetic owner','roles':['admin']}).status_code==409
    assert client.post('/v2/team/setup/assign',json={}).json()['assigned']==0
    assert set(client.get('/me').json()['roles'])=={'admin','buyer'}
    assert client.get('/v2/me/day').json()['team_setup']['has_profile']


def test_role_changes_apply_to_live_sessions_and_local_profiles_stay_protected(client):
    owner_cookie=owner(client); queued=task('finance');link=pending(client,roles=['finance'])
    with Session(app.state.engine) as db: member_cookie=local_auth.setup(db,token_of(link),PASSWORD)
    client.cookies.set('slim_session',member_cookie)
    assert client.get('/v2/finance/cash-ledger/dictionary').status_code==200
    client.cookies.set('slim_session',owner_cookie)
    person=next(p for p in client.get('/employees').json() if p['id']==link['id'])
    body={'name':person['name'],'subject':person['subject'],'roles':['buyer'],'active':True,'version':person['version']}
    response=client.put('/employees/'+link['id'],json=body);assert response.status_code==200,response.text
    with Session(app.state.engine) as db: assert db.get(Task,queued).assignee_id is None
    client.cookies.set('slim_session',member_cookie)
    assert client.get('/me').json()['roles']==['buyer']
    assert client.get('/v2/finance/cash-ledger/dictionary').status_code==403
    login(client,'head')
    assert client.put('/employees/'+link['id'],json={**body,'roles':['admin'],'version':response.json()['version']}).status_code==403


def test_invite_rotation_is_versioned_and_does_not_reset_a_password(client):
    owner_cookie=owner(client);first=pending(client)
    body={'version':first['version'],'account_version':first['account_version']}
    endpoint='/v2/team/setup/members/'+first['id']+'/invitation'
    response=client.post(endpoint,json=body);assert response.status_code==200,response.text
    second=response.json();assert token_of(first)!=token_of(second)
    assert client.post(endpoint,json=body).status_code==409
    with Session(app.state.engine) as db:
        with pytest.raises(HTTPException): local_auth.setup(db,token_of(first),PASSWORD)
        local_auth.setup(db,token_of(second),PASSWORD)
    client.cookies.set('slim_session',owner_cookie)
    assert client.post(endpoint,json={'version':second['version'],'account_version':second['account_version']}).status_code==409
    status=client.get('/v2/team/setup').json()
    assert token_of(first) not in json.dumps(status) and token_of(second) not in json.dumps(status)


def test_assignment_balances_queues_preserves_owners_and_excludes_inactive_people(client):
    owner(client)
    with Session(app.state.engine) as db:
        db.add_all([Employee(id='buyer-a',tenant_id='demo',name='Synthetic A',subject='external:a',roles=['buyer'],active=True),
            Employee(id='buyer-b',tenant_id='demo',name='Synthetic B',subject='external:b',roles=['buyer'],active=True),
            Employee(id='buyer-off',tenant_id='demo',name='Synthetic Off',subject='external:off',roles=['buyer'],active=False),
            Employee(id='buyer-unlinked',tenant_id='demo',name='Synthetic Unknown',subject=None,roles=['buyer'],active=True)])
        db.commit()
    kept=task(assignee_id='buyer-a');ids=[task() for _ in range(7)]
    assert client.post('/v2/team/setup/assign',json={}).status_code==200
    with Session(app.state.engine) as db:
        assert db.get(Task,kept).assignee_id=='buyer-a'
        rows=list(db.scalars(select(Task).where(Task.tenant_id=='demo',Task.role=='buyer',Task.status.not_in(('done','cancelled')))))
        assert {r.assignee_id for r in rows}=={'buyer-a','buyer-b'}
        assert abs(sum(r.assignee_id=='buyer-a' for r in rows)-sum(r.assignee_id=='buyer-b' for r in rows))<=1
    assert client.post('/v2/team/setup/assign',json={}).json()['assigned']==0


def test_foreign_member_and_duplicate_request_do_not_change_existing_accounts(client):
    owner(client);identity=str(uuid4());link=pending(client,id=identity)
    assert client.post('/v2/team/setup/members',json={'id':identity,'name':'Synthetic duplicate','login':'different.login','roles':['admin']}).status_code==409
    with Session(app.state.engine) as db:
        db.add(Employee(id='foreign-person',tenant_id='other',name='Synthetic foreign',subject='external:foreign',roles=['buyer'],active=True));db.commit()
    assert client.post('/v2/team/setup/members/foreign-person/invitation',json={'version':1,'account_version':1}).status_code==404
    with Session(app.state.engine) as db: assert db.get(LocalAccount,identity).roles==['buyer']
