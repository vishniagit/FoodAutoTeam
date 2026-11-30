"""E13 uses synthetic identities and SQLite only; no marketplace requests."""
import hashlib
from datetime import timedelta
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client
from apps.api.models import OIDCSession, Audit, now
from apps.api.role_policy_models import RolePolicy
from apps.api.workspace_models import Employee
from apps.api.security import PERMISSIONS, effective_roles, permissions
from apps.api.services import access_policy as pure, access_policy_runtime as personal
from apps.api.services.access_scope_guard import bind_effective_actor
from apps.api.services import role_policies as service

TENANT = 'e13-fixture'


def identity(client, role='admin', subject=None, tenant=TENANT):
    subject = subject or 'e13-' + role
    token = 'fixture-session-' + tenant + '-' + subject
    with Session(client.app.state.engine) as db:
        row = db.get(OIDCSession, hashlib.sha256(token.encode()).hexdigest())
        if row is None:
            db.add(OIDCSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), subject=subject,
                               roles=[role], tenant_id=tenant, expires_at=now()+timedelta(hours=1)))
        if not db.scalar(select(Employee.id).where(Employee.tenant_id == tenant, Employee.subject == subject)):
            db.add(Employee(tenant_id=tenant, name=subject, subject=subject, roles=[role], active=True))
        db.commit()
    client.cookies.set('slim_session', token)
    return subject


@pytest.fixture
def admin(client):
    identity(client)
    return client


def preview(client, code='logistician', version=0, **options):
    body = {'version': version, 'grants': [], 'denies': [], **options}
    result = client.post(f'/v3/settings/roles/{code}/preview', json=body)
    assert result.status_code == 200, result.text
    return body | {'preview_hash': result.json()['preview_hash']}, result.json()


def test_catalog_detail_empty_history_and_read_only_head(admin):
    data = admin.get('/v3/settings/roles').json()
    assert data['can_write'] and len(data['roles']) == 10 and len(data['areas']) == 19  # M19 adds «Маркетинг»
    assert all(row['version'] == 0 for row in data['roles'])
    assert all(row['label'] for row in data['extra_permissions'])
    assert admin.get('/v3/settings/roles/history').json() == {'items': []}
    with Session(admin.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(RolePolicy)) == 0
    identity(admin, 'head')
    assert admin.get('/v3/settings/roles').json()['can_write'] is False
    assert admin.get('/v3/settings/roles/head').status_code == 200
    assert admin.post('/v3/settings/roles', json={'label': 'Ассистент', 'base_role': 'head'}).status_code == 403
    identity(admin, 'marketplace_manager')
    assert admin.get('/v3/settings/roles').status_code == 403


@pytest.mark.parametrize('bad', ['unknown.read', 'finance.payroll', 'finance.payroll.read', 'other.payroll.write', 'audit.write', 'system.read'])
@pytest.mark.parametrize('field', ['grants', 'denies'])
def test_invalid_and_forbidden_permissions(admin, bad, field):
    response = admin.post('/v3/settings/roles/logistician/preview', json={'version': 0, field: [bad]})
    assert response.status_code == 422


def test_preview_save_fresh_session_reset_and_audit(admin):
    identity(admin, 'logistician')
    before = admin.get('/v3/me').json()
    assert 'finance.read' not in before['permissions']
    identity(admin)
    body, impact = preview(admin, grants=['finance.read'])
    affected = next(p for p in impact['people'] if p['name'] == 'e13-logistician')
    assert affected['added'] == ['finance.read'] and affected['opened_sections'] == ['finance']
    saved = admin.patch('/v3/settings/roles/logistician', json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()['version'] == 1 and saved.json()['changed']
    identity(admin, 'logistician')  # Reuses the exact same session token.
    me = admin.get('/v3/me').json()
    assert 'finance.read' in me['permissions'] and 'finance' in me['sections']
    identity(admin)
    body, impact = preview(admin, version=1)
    reset = admin.post('/v3/settings/roles/logistician/reset', json={'version': 1, 'preview_hash': body['preview_hash']})
    assert reset.status_code == 200, reset.text
    assert reset.json()['version'] == 2 and not reset.json()['changed']
    identity(admin, 'logistician')
    assert 'finance.read' not in admin.get('/v3/me').json()['permissions']
    identity(admin)
    history = admin.get('/v3/settings/roles/history').json()['items']
    assert history[0]['operation'] == 'reset' and history[0]['removed'] == ['finance.read']
    assert history[1]['added'] == ['finance.read'] and history[1]['actor'] == 'e13-admin'


def test_cas_and_required_stale_preview(admin):
    body = {'version': 0, 'grants': ['finance.read'], 'denies': []}
    assert admin.patch('/v3/settings/roles/logistician', json=body).status_code == 409
    body, _ = preview(admin, grants=['finance.read'])
    different = {**body, 'grants': ['finance.write']}
    assert admin.patch('/v3/settings/roles/logistician', json=different).status_code == 409
    identity(admin, 'logistician', 'new-person')
    identity(admin)
    assert admin.patch('/v3/settings/roles/logistician', json=body).status_code == 409
    body, _ = preview(admin, grants=['finance.read'])
    assert admin.patch('/v3/settings/roles/logistician', json=body).status_code == 200
    stale = admin.patch('/v3/settings/roles/logistician', json=body)
    assert stale.status_code == 409 and 'Обновите страницу' in stale.text


def test_admin_editor_and_last_admin_protection(admin):
    response = admin.post('/v3/settings/roles/admin/preview', json={'version': 0, 'denies': ['team.write']})
    assert response.status_code == 409
    response = admin.post('/v3/settings/roles/admin/preview', json={'version': 0, 'denies': ['approvals.configure']})
    assert response.status_code == 409 and 'Последний' in response.text
    with Session(admin.app.state.engine) as db:
        with pytest.raises(Exception) as error:
            service.protect_membership(db, {'id': 'e13-admin', 'tenant_id': TENANT, 'roles': ['admin']}, 'e13-admin', ['viewer'], True)
        assert error.value.status_code == 409


def test_custom_role_base_gates_denies_archive_restore_cross_tenant(admin):
    response = admin.post('/v3/settings/roles', json={'label': 'Ассистент руководителя', 'base_role': 'head'})
    assert response.status_code == 201, response.text
    role = response.json();code = role['code']
    assert code.startswith('custom_') and role['permissions'] == sorted(PERMISSIONS['head'])
    body, _ = preview(admin, code, 1, denies=['finance.write'])
    assert admin.patch('/v3/settings/roles/'+code, json=body).status_code == 200
    identity(admin, code, 'assistant')
    me = admin.get('/v3/me').json()
    assert me['roles'] == [code] and me['effective_roles'] == ['head']
    assert 'finance.write' not in me['permissions'] and 'finance.read' in me['permissions']
    assert admin.get('/v3/settings/roles').status_code == 200  # head role gate
    assert admin.get('/v3/finance/pnl').status_code != 403
    identity(admin)
    archive = admin.post(f'/v3/settings/roles/{code}/archive', json={'version': 2})
    assert archive.status_code == 409 and 'assistant' in archive.text
    with Session(admin.app.state.engine) as db:
        person = db.scalar(select(Employee).where(Employee.subject == 'assistant'))
        person.roles = ['designer']
        for session in db.scalars(select(OIDCSession).where(OIDCSession.subject == 'assistant')): session.roles = ['designer']
        db.commit()
    assert admin.post(f'/v3/settings/roles/{code}/archive', json={'version': 2}).status_code == 200
    assert admin.post(f'/v3/settings/roles/{code}/restore', json={'version': 3}).status_code == 200
    identity(admin, tenant='other-organization')
    assert admin.get('/v3/settings/roles/'+code).status_code == 404
    assert admin.patch('/v3/settings/roles/'+code, json={'version': 4}).status_code == 404


def test_custom_limit_and_unknown_base(admin):
    assert admin.post('/v3/settings/roles', json={'label': 'Роль', 'base_role': 'unknown'}).status_code == 422
    with Session(admin.app.state.engine) as db:
        for i in range(20):
            db.add(RolePolicy(tenant_id=TENANT, code=f'custom_{i}', label=f'Роль {i}', base_role='head', grants=[], denies=[], archived=True, version=1, updated_by='fixture'))
        db.commit()
    assert admin.post('/v3/settings/roles', json={'label': 'Лишняя роль', 'base_role': 'head'}).status_code == 409


def test_pure_composition_deny_wins_and_internal_profiles_unchanged():
    actor = {'id': 'person', 'tenant_id': TENANT, 'roles': ['custom_assistant']}
    policies = {'custom_assistant': {'base_role': 'head', 'grants': ['procurement.read'], 'denies': ['finance.write'], 'archived': False, 'version': 1}}
    configuration = {'grants': ['finance.write'], 'denies': ['tasks.write'], 'brands': {'mode': 'allowlist', 'values': ['Бренд']}, 'categories': {'mode': 'all'}}
    context = pure.calculate(actor, configuration, 1, policies, 1)
    bound = bind_effective_actor(actor, context)
    assert effective_roles(bound) == {'head'}
    assert 'finance.write' not in permissions(bound) and 'tasks.write' not in permissions(bound)
    assert 'procurement.read' in permissions(bound) and context.brands.mode == 'allowlist'
    assert not pure.calculate(actor, {**configuration, 'blocked': True}, 2, policies, 1).permissions
    assert permissions({'id': 'system:worker', 'roles': ['head']}) == PERMISSIONS['head']
    with pytest.raises(ValueError): pure.calculate(actor)


def test_demo_and_service_profiles_ignore_tenant_role_overrides(admin):
    with Session(admin.app.state.engine) as db:
        db.add(RolePolicy(tenant_id='demo', code='head', label='Руководитель', base_role='head', grants=[], denies=['finance.read'], archived=False, version=1, updated_by='fixture'))
        db.commit()
        for subject, demo in [('demo:head', True), ('system:worker', False)]:
            actor = {'id': subject, 'tenant_id': 'demo', 'roles': ['head'], 'demo': demo}
            assert 'finance.read' in personal.resolve(db, actor).permissions
    from test_api import login
    login(admin)
    assert 'finance.read' in admin.get('/v3/me').json()['permissions']


def test_unknown_assignment_rejected_and_custom_accepted(admin):
    assert admin.post('/v3/admin/users', json={'name': 'Участник', 'login': 'fixture-member',
                                              'roles': ['custom_missing']}).status_code == 422
    role = admin.post('/v3/settings/roles', json={'label': 'Помощник', 'base_role': 'designer'}).json()
    result = admin.post('/v3/admin/users', json={'name': 'Участник', 'login': 'fixture-member',
                                                'roles': [role['code']]})
    assert result.status_code == 201, result.text
    assert admin.get('/v3/team/people').status_code == 200


@pytest.mark.parametrize('base', sorted(PERMISSIONS))
def test_every_custom_role_uses_one_base_role_function(base):
    from apps.api.services.task_visibility import task_predicates
    user = {'id': 'custom-fixture', 'tenant_id': TENANT, 'roles': ['custom_fixture']}
    context = pure.calculate(user, role_policies={'custom_fixture': {'base_role': base, 'grants': [], 'denies': [], 'version': 1}}, role_version=1)
    bound = bind_effective_actor(user, context)
    assert effective_roles(bound) == {base}
    assert permissions(bound) == PERMISSIONS[base]
    expected = {'id': user['id'], 'tenant_id': TENANT, 'roles': [base]}
    assert [str(row.compile(compile_kwargs={'literal_binds': True})) for row in task_predicates(bound)] == [str(row.compile(compile_kwargs={'literal_binds': True})) for row in task_predicates(expected)]


def test_team_assignment_cas_and_fresh_local_session(admin):
    from apps.api.local_account_models import LocalAccount
    with Session(admin.app.state.engine) as db:
        db.add(LocalAccount(id='role-member', tenant_id=TENANT, login='e13-role-member', roles=['designer'], password_hash='synthetic-not-a-credential'))
        db.commit()
    identity(admin, 'designer', 'local:role-member')
    identity(admin)
    role = admin.post('/v3/settings/roles', json={'label': 'Ассистент', 'base_role': 'head'}).json()
    body, _ = preview(admin, role['code'], 1, denies=['finance.write'])
    assert admin.patch('/v3/settings/roles/'+role['code'], json=body).status_code == 200
    people = admin.get('/v3/team/people').json()['items']
    person = next(p for p in people if p['name'] == 'local:role-member')
    assert person['can_assign_roles']
    path = f"/v3/team/people/{person['id']}/roles"
    assert admin.put(path, json={'version': person['version'], 'roles': []}).status_code == 422
    assert admin.put(path, json={'version': person['version'], 'roles': [role['code']]}).status_code == 200
    assert admin.put(path, json={'version': person['version'], 'roles': ['designer']}).status_code == 409
    identity(admin, 'designer', 'local:role-member')
    me = admin.get('/v3/me').json()
    assert me['roles'] == [role['code']] and 'finance.write' not in me['permissions']
    identity(admin, tenant='separate-tenant')
    assert admin.put(path, json={'version': person['version']+1, 'roles': ['head']}).status_code == 404


def test_role_deny_survives_personal_grant_and_stales_preview(admin):
    from uuid import uuid4
    identity(admin, 'logistician')
    identity(admin)
    body, _ = preview(admin, denies=['tasks.write'])
    assert admin.patch('/v3/settings/roles/logistician', json=body).status_code == 200
    body, _ = preview(admin, version=1, grants=['finance.read'], denies=['tasks.write'])
    with Session(admin.app.state.engine) as db:
        personal.save(db, {'id': 'e13-admin', 'roles': ['admin'], 'tenant_id': TENANT}, pure.subject_hash('e13-logistician'), personal.Input.model_validate({
            'version': 0, 'identity_source': {'kind': 'manual_verified_subject', 'subject': 'e13-logistician'},
            'configuration': {'grants': ['tasks.write'], 'denies': ['catalog.read'], 'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}},
            'source_ref': 'Synthetic fixture', 'source_note': 'Synthetic personal permission test', 'idempotency_key': str(uuid4())}))
        db.commit()
    assert admin.patch('/v3/settings/roles/logistician', json=body).status_code == 409
    identity(admin, 'logistician')
    me = admin.get('/v3/me').json()
    assert 'tasks.write' not in me['permissions'] and 'catalog.read' not in me['permissions']


def test_personal_policy_cannot_remove_last_admin_configuration(admin):
    from uuid import uuid4
    with Session(admin.app.state.engine) as db:
        body = personal.Input.model_validate({'version': 0, 'identity_source': {'kind': 'manual_verified_subject', 'subject': 'e13-admin'},
            'configuration': {'denies': ['approvals.configure'], 'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}},
            'source_ref': 'Synthetic fixture', 'source_note': 'Last administrator check', 'idempotency_key': str(uuid4())})
        with pytest.raises(Exception) as error:
            personal.save(db, {'id': 'e13-admin', 'roles': ['admin'], 'tenant_id': TENANT}, pure.subject_hash('e13-admin'), body)
        assert error.value.status_code == 409


def test_writer_rechecks_local_role_after_acquiring_tenant_lock(admin):
    from apps.api.local_account_models import LocalAccount
    with Session(admin.app.state.engine) as db:
        account = LocalAccount(id='revoked-admin', tenant_id=TENANT, login='revoked-admin', roles=['admin'], password_hash='synthetic-not-a-credential')
        db.add(account);db.commit()
        verified = {'id': 'local:revoked-admin', 'roles': ['admin'], 'tenant_id': TENANT}
        stale = bind_effective_actor(verified, personal.resolve(db, verified))
        account.roles = ['viewer'];db.commit()
        with pytest.raises(Exception) as error:
            service.create(db, stale, service.NewRole(label='Попытка записи', base_role='head'))
        assert error.value.status_code == 403


def test_custom_working_role_keeps_task_choices_and_automatic_assignment(admin):
    from apps.api.models import Task
    identity(admin, 'buyer', 'custom-buyer-subject')
    identity(admin)
    code = admin.post('/v3/settings/roles', json={'label': 'Помощник закупщика', 'base_role': 'buyer'}).json()['code']
    with Session(admin.app.state.engine) as db:
        person = db.scalar(select(Employee).where(Employee.subject == 'custom-buyer-subject'))
        person.roles = [code]
        for row in db.scalars(select(OIDCSession).where(OIDCSession.subject == person.subject)): row.roles = [code]
        person_id = person.id
        db.commit()
    identity(admin, code, 'custom-buyer-subject')
    me = admin.get('/v3/me').json()
    assert me['effective_roles'] == ['buyer']
    choices = admin.get('/v3/tasks/filters').json()
    assert any(p['id'] == person_id and p['roles'] == ['buyer'] for p in choices['people'])
    task = admin.post('/v3/tasks', json={'title': 'Задача помощника закупщика', 'role': 'buyer'})
    assert task.status_code == 201, task.text
    with Session(admin.app.state.engine) as db:
        row = db.get(Task, task.json()['id'])
        assert row.assignee_id == person_id


def test_last_bearer_admin_is_protected_without_stored_oidc_session(admin):
    with Session(admin.app.state.engine) as db:
        user = {'id': 'bearer-only-admin', 'tenant_id': 'bearer-fixture', 'roles': ['admin']}
        db.add(Employee(tenant_id=user['tenant_id'], subject=user['id'], name='Администратор с токеном', roles=['viewer'], active=True))
        db.commit()
        body = service.Change(version=0, denies=['approvals.configure'])
        with pytest.raises(Exception) as error:
            service.preview(db, user, 'admin', body)
        assert error.value.status_code == 409
