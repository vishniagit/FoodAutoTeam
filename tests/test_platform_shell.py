"""P2 contracts on an isolated database; no marketplace or other network I/O."""
from itertools import product
from datetime import timedelta
import json
from pathlib import Path
import socket
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import SKU, Task, now
from apps.api.ai_table_models import AITable
from apps.api.marketplace_work_models import MarketplaceOffer
from apps.api.report_models import SavedReport
from apps.api.platform_models import PlatformUserPrefs
from test_platform_v3 import client, login_owner, create_user, token, PASSWORD  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('P2 tests must not use network')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)


def test_search_auth_empty_and_literal_wildcards(client):
    assert client.get('/api/v3/search?q=test').status_code == 401
    login_owner(client)
    assert client.get('/api/v3/search').json() == {'items': []}
    assert client.get('/api/v3/search?q=%20%20').json() == {'items': []}
    assert client.get('/api/v3/search', params={'q': 'a'*121}).status_code == 422
    with Session(client.app.state.engine) as db:
        db.add(SKU(tenant_id='demo', code='percent', name='Скидка 50%', category='', stock=0, price=1, cost=0))
        db.commit()
    assert len(client.get('/api/v3/search', params={'q': '%'}).json()['items']) == 1
    assert client.get('/api/v3/search', params={'q': '_'}).json()['items'] == []


def test_search_types_limit_articles_acl_and_tenant(client):
    login_owner(client)
    subject = client.get('/api/v3/me').json()['id']
    with Session(client.app.state.engine) as db:
        for i in range(12):
            db.add(SKU(id=f'sku{i}', tenant_id='demo', code=f'code{i}', name=f'Поиск товар {i:02}', category='', stock=1, price=1, cost=0))
            db.add(Task(tenant_id='demo', title=f'Поиск задача {i}', role='designer', due_at=now()))
        db.add(MarketplaceOffer(tenant_id='demo', account_id='unused', external_sku='12345', article='МП-артикул', sku_id='sku0'))
        for tenant, owner, suffix, acl in [('demo', subject, 'own', {}), ('demo', 'other', 'hidden', {}),
                                          ('other', subject, 'tenant', {}), ('demo', 'other', 'shared', {'read': ['admin']})]:
            db.add(AITable(id=f'table-{suffix}', tenant_id=tenant, owner=owner, name='Поиск таблица', acl=acl))
            db.add(SavedReport(id=f'report-{suffix}', tenant_id=tenant, owner=owner, name='Поиск отчёт', acl=acl,
                query={'metrics': ['units'], 'dimensions': ['day'], 'period': {'since': '2026-10-01', 'until': '2026-10-31'}}))
        db.commit()
    rows = client.get('/api/v3/search?q=поиск').json()['items']
    for kind in ('product', 'task'):
        assert len([r for r in rows if r['kind'] == kind]) == 8
    assert {'table-tenant', 'report-tenant'}.isdisjoint(r['id'] for r in rows)
    # Admin can see private documents, but never another tenant.
    assert len([r for r in rows if r['kind'] == 'table']) == 3
    for q in ('CODE0', 'мп-АРТИКУЛ', '12345'):
        assert client.get('/api/v3/search', params={'q': q}).json()['items'][0]['id'] == 'sku0'
    invite = create_user(client, 'designer', ['designer']).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invite), 'password': PASSWORD}).status_code == 200
    rows = client.get('/api/v3/search?q=Поиск').json()['items']
    assert not any(r['kind'] in ('table', 'report') for r in rows)
    assert len([r for r in rows if r['kind'] == 'task']) == 8


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_myday_personal_tasks_and_role_acl(client, role):
    assert client.get('/api/v3/myday').status_code == 401
    login_owner(client)
    invite = create_user(client, 'role-user', [role]).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invite), 'password': PASSWORD}).status_code == 200
    empty = client.get('/api/v3/myday')
    assert empty.status_code == 200, empty.text
    assert empty.json()['tasks']['items'] == []
    from apps.api.workspace_models import Employee
    with Session(client.app.state.engine) as db:
        employee = db.scalar(select(Employee).where(Employee.subject == invite['user']['subject']))
        db.add(Task(tenant_id='demo', title='Личная задача', role=role, assignee_id=employee.id, due_at=now()))
        from apps.api.services import audit
        audit.log(db, {'tenant_id': 'demo', 'id': employee.subject}, 'task.created', {})
        db.commit()
    # Refresh the stale snapshot through the actual worker publication path.
    from apps.api.services import platform_snapshots
    with Session(client.app.state.engine) as db:
        user = platform_snapshots.current_actor(db, invite['user']['subject'], 'demo')
    pk = platform_snapshots.enqueue(client.app.state.engine, user, 'myday', {'role': role})
    assert not platform_snapshots.refresh(client.app.state.engine, pk)
    assert platform_snapshots.refresh(client.app.state.engine, pk, at=now()+timedelta(seconds=60))
    data = client.get('/api/v3/myday').json()
    assert data['role'] == role and data['tasks']['items'][0]['title'] == 'Личная задача'
    assert not data['refreshing']
    if role != 'head':
        assert client.get('/api/v3/myday?role=head').status_code == 403


def test_prefs_legacy_normalization_and_authoritative_full_payload(client):
    login_owner(client)
    me = client.get('/api/v3/me').json()
    with Session(client.app.state.engine) as db:
        db.add(PlatformUserPrefs(tenant_id='demo', subject=me['id'], prefs={'density': 'comfortable'}))
        db.commit()
    assert client.get('/api/v3/me').json()['prefs']['density'] == 'comfort'
    accents = json.loads((Path(__file__).parents[1]/'apps/platform/src/ui/accents.tokens.json').read_text())['light']
    for accent, density in product(accents, ['compact', 'comfort', 'spacious']):
        value = {**me['prefs'], 'accent': accent, 'density': density, 'direction': 'b',
                 'open_tabs': [{'kind': 'product', 'id': 'sku-1', 'title': 'Товар'}]}
        assert client.put('/api/v3/me/prefs', json=value).json() == value
        assert client.get('/api/v3/me').json()['prefs'] == value
    for patch in ({'accent': 'red'}, {'density': 'wide'}, {'direction': 'c'}, {'theme': 'black'}, {'open_tabs': [{'kind': 'bad', 'id': '../', 'title': 'x'}]}):
        assert client.put('/api/v3/me/prefs', json=patch).status_code == 422
    assert client.put('/api/v3/me/prefs', json={'density': 'comfortable'}).json()['density'] == 'comfort'


def test_prefs_drop_unknown_tabs_and_sections_instead_of_failing():
    # Saved prefs from a newer or rolled-back release must not break /v3/me.
    from apps.api.domains.platform_v3.schemas import Prefs, readable_prefs
    stored = {'theme': 'dark',
              'open_tabs': [{'kind': 'future_kind', 'id': 'x', 'title': 'X'}, {'kind': 'task', 'id': 't1', 'title': 'T'},
                            {'kind': 'task', 'id': 'bad id!', 'title': 'B'}, 'junk'],
              'pinned_sections': ['home', 'future_section', 5]}
    value = readable_prefs(stored)
    assert [(t['kind'], t['id']) for t in value['open_tabs']] == [('task', 't1')]
    assert value['pinned_sections'] == ['home'] and value['theme'] == 'dark'
    assert Prefs.model_validate(value).theme == 'dark'
    assert readable_prefs({'open_tabs': 'junk'})['open_tabs'] == [] and readable_prefs(None) == {}
