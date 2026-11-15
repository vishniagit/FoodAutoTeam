from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import ApprovalDecision, Notification
from apps.api.security import actor
from test_api import client, login
from test_operations import create_sku


def parallel(client, roles=None, sku=None):
    route = client.post('/approval-templates', json={
        'name': 'Параллельная проверка', 'roles': roles or ['finance', 'head'], 'mode': 'parallel',
    })
    assert route.status_code == 201, route.text
    body = {'title': 'Проверить предложение', 'template_id': route.json()['id']}
    if sku:
        body.update(object_type='sku', object_id=sku['id'], object_version=sku['version'])
    result = client.post('/approvals', json=body)
    assert result.status_code == 201, result.text
    return route.json(), result.json()


def decision(client, a, version, role=None, action='approve', comment='Проверено по условиям маршрута'):
    body = {'version': version, 'decision': action, 'comment': comment}
    if role is not None: body['role'] = role
    return client.post('/approvals/' + a['id'] + '/decision', json=body)


def waiting(a):
    with Session(app.state.engine) as db:
        return list(db.scalars(select(Notification).where(
            Notification.kind == 'approval.waiting', Notification.object_ref.in_([
                f"{a['id']}:{i}" for i in range(len(a['route']))
            ]))))


def test_parallel_reverse_order_cas_and_once_per_role(client):
    login(client)
    _, a = parallel(client)
    assert a['mode'] == 'parallel' and a['current_role'] is None
    assert a['pending_roles'] == ['finance', 'head'] and a['can_decide']
    assert {n.role for n in waiting(a)} == {'finance', 'head'}
    first = decision(client, a, 1).json()
    assert first['status'] == 'pending' and first['pending_roles'] == ['finance']
    assert not first['can_decide'] and first['decisions'][0]['step'] == 1
    assert decision(client, a, 2).status_code == 403
    login(client, 'finance')
    assert decision(client, a, 1).status_code == 409
    result = decision(client, a, 2)
    assert result.status_code == 200, result.text
    assert result.json()['status'] == 'approved' and result.json()['pending_roles'] == []
    assert len(result.json()['decisions']) == 2
    assert all(n.resolved_at for n in waiting(a))
    assert decision(client, a, 3).status_code == 409


def test_parallel_rejection_resolves_every_role_and_requires_comment(client):
    login(client)
    _, a = parallel(client, ['buyer', 'finance', 'head'])
    assert decision(client, a, 1, action='reject', comment='').status_code == 422
    result = decision(client, a, 1, action='reject', comment='Уточнить условия').json()
    assert result['status'] == 'rejected' and result['pending_roles'] == []
    assert all(n.resolved_at for n in waiting(a))
    login(client, 'buyer')
    assert decision(client, a, 2).status_code == 409


def test_route_mode_is_snapshotted_and_invalid_mode_rejected(client):
    login(client)
    t, a = parallel(client)
    changed = client.put('/approval-templates/' + t['id'], json={
        'name': t['name'], 'roles': ['buyer'], 'mode': 'sequential', 'version': t['version'],
    })
    assert changed.status_code == 200
    assert client.get('/approvals').json()[0]['mode'] == 'parallel'
    assert client.get('/approvals').json()[0]['route'] == ['finance', 'head']
    assert client.put('/approval-templates/' + t['id'], json={
        'name': t['name'], 'roles': ['head'], 'mode': 'parallel', 'version': 1,
    }).status_code == 409
    assert client.post('/approval-templates', json={
        'name': 'Ошибочный режим', 'roles': ['head'], 'mode': 'unknown',
    }).status_code == 422
    new = client.post('/approvals', json={'title': 'Следующая заявка', 'template_id': t['id']}).json()
    assert new['mode'] == 'sequential' and new['pending_roles'] == ['buyer']


def test_multiple_roles_require_explicit_choice_and_do_not_impersonate(client):
    login(client)
    _, a = parallel(client)
    app.dependency_overrides[actor] = lambda: {
        'id': 'multi-role-user', 'roles': ['head', 'finance'], 'tenant_id': 'demo', 'demo': True,
    }
    assert decision(client, a, 1).status_code == 422
    assert decision(client, a, 1, role='buyer').status_code == 403
    assert decision(client, a, 1, role='finance').json()['pending_roles'] == ['head']
    assert decision(client, a, 2, role='finance').status_code == 403
    assert decision(client, a, 2, role='head').json()['status'] == 'approved'


def test_parallel_tenant_scope_and_unrelated_role_cannot_decide(client):
    login(client)
    t, a = parallel(client)
    login(client, 'designer')
    assert client.get('/approvals').json() == []
    assert decision(client, a, 1).status_code == 404
    app.dependency_overrides[actor] = lambda: {
        'id': 'another-tenant', 'roles': ['finance', 'head'], 'tenant_id': 'other', 'demo': True,
    }
    assert client.get('/approvals').json() == []
    assert decision(client, a, 1).status_code == 404
    assert client.post('/approvals', json={'title': 'Чужой шаблон', 'template_id': t['id']}).status_code == 404


def test_parallel_final_sku_gate_rolls_back_decision_and_notifications(client):
    login(client)
    sku = create_sku(client)
    _, a = parallel(client, sku=sku)
    assert decision(client, a, 1).status_code == 200
    app.dependency_overrides[actor] = lambda: {
        'id': 'finance-subject', 'roles': ['finance'], 'tenant_id': 'demo', 'demo': False,
    }
    assert decision(client, a, 2).status_code == 422
    result = client.get('/approvals').json()[0]
    assert result['version'] == 2 and result['status'] == 'pending'
    assert result['pending_roles'] == ['finance'] and len(result['decisions']) == 1
    assert next(n for n in waiting(a) if n.role == 'finance').resolved_at is None
    with Session(app.state.engine) as db:
        assert len(list(db.scalars(select(ApprovalDecision).where(ApprovalDecision.approval_id == a['id'])))) == 1


def test_concurrent_parallel_roles_have_one_cas_winner_then_retry(client):
    login(client)
    _, a = parallel(client)
    app.dependency_overrides[actor] = lambda: {
        'id': 'multi-role-user', 'roles': ['head', 'finance'], 'tenant_id': 'demo', 'demo': True,
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda role: decision(client, a, 1, role=role), ['head', 'finance']))
    assert sorted(r.status_code for r in results) == [200, 409]
    latest = client.get('/approvals').json()[0]
    assert latest['version'] == 2 and len(latest['decisions']) == 1
    assert decision(client, a, 2, role=latest['pending_roles'][0]).json()['status'] == 'approved'
    assert len(waiting(a)) == 2 and all(n.resolved_at for n in waiting(a))
