"""P23: personal layouts, audit, scoped drill-down. All I/O is local SQLite."""
import socket
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.platform_models import PlatformUserPrefs
from apps.api.domains.platform_v3.schemas import Prefs
from test_platform_v3 import client, login_owner, create_user, token, PASSWORD  # noqa: F401
from test_platform_api_core import engine, client as core_client, populated  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*_a, **_kw):
        raise AssertionError('P23 forbids outbound connections')
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_personal_layout_help_and_motion_are_persisted_and_audited(client, role):
    assert client.put('/api/v3/me/prefs', json={}).status_code == 401
    login_owner(client)
    invite = create_user(client, 'p23-' + role, [role]).json()
    assert client.post('/api/v3/auth/accept-invite', json={'token': token(invite), 'password': PASSWORD}).status_code == 200
    me = client.get('/api/v3/me').json()
    assert me['prefs']['screen_layouts'] == {} and me['prefs']['help_progress'] == {}
    saved = {**me['prefs'], 'reduced_motion': True,
             'help_progress': {'shell-v1': 'skipped', 'home-v1': 'done'},
             'object_paths': {'product:sku-1': '/products/sku-1?tab=sales&period=2026-10&provider=wb',
                              'product:sku-2': '/products/sku-2?tab=audit&auditProvider=ozon&auditDays=7'},
             'screen_layouts': {'home': {'blocks': [
                 {'id': 'tasks', 'width': 'half', 'hidden': False, 'collapsed': True},
                 {'id': 'summary', 'width': 'full', 'hidden': True, 'collapsed': False},
                 # H17: the top blocks of «Мой день» use the S/L widths of the 12-column grid.
                 {'id': 'ai-summary', 'width': 'third', 'hidden': False, 'collapsed': False},
                 {'id': 'anomalies', 'width': 'large', 'hidden': False, 'collapsed': False}]}}}
    response = client.put('/api/v3/me/prefs', json=saved)
    assert response.status_code == 200, response.text
    assert client.get('/api/v3/me').json()['prefs'] == saved
    with Session(client.app.state.engine) as db:
        row = db.get(PlatformUserPrefs, (me['tenant_id'], me['id']))
        assert row.prefs == saved
        event = db.scalar(select(Audit).where(Audit.actor == me['id'], Audit.action == 'platform.prefs.updated'))
        assert event.detail == saved
    login_owner(client, tenant='other', login='other-owner')
    assert client.get('/api/v3/me').json()['prefs']['screen_layouts'] == {}


@pytest.mark.parametrize('patch', [
    {'screen_layouts': {'home': {'blocks': [{'id': 'x', 'width': 'quarter'}]}}},
    {'screen_layouts': {'home': {'blocks': [{'id': 'x'}, {'id': 'x'}]}}},
    {'screen_layouts': {'../home': {'blocks': []}}},
    {'screen_layouts': {'home': {'blocks': [{'id': 'x', 'permission': 'admin'}]}}},
    {'screen_layouts': {'home': {'blocks': [{'id': str(i)} for i in range(81)]}}},
    {'help_progress': {'shell-v1': 'invented'}},
    {'object_paths': {'product:x': '//other.example/products/x'}},
    {'object_paths': {'product:x': '/products/x?return=https://other.example'}},
    {'object_paths': {'product:x': '/products/x#unexpected'}},
    {'object_paths': {'product:x': '/products/x?tab=audit&auditProvider=unknown'}},
    {'object_paths': {'product:x': '/products/x?tab=audit&auditDays=91'}},
    {'object_paths': {'product:x': '/products/x?tab=sales&auditDays=7'}},
])
def test_invalid_screen_settings_are_rejected_without_writes(client, patch):
    login_owner(client)
    before = client.get('/api/v3/me').json()['prefs']
    response = client.put('/api/v3/me/prefs', json={**before, **patch})
    assert response.status_code == 422, response.text
    assert client.get('/api/v3/me').json()['prefs'] == before
    with Session(client.app.state.engine) as db:
        assert not db.scalars(select(Audit).where(Audit.action == 'platform.prefs.updated')).all()


def test_reset_preserves_other_personal_and_future_section_preferences(client):
    login_owner(client)
    prefs = Prefs().model_dump()
    prefs.update(screen_layouts={'home': {'blocks': [{'id': 'summary', 'width': 'half', 'hidden': False, 'collapsed': True}]}},
                 help_progress={'home-v1': 'done'}, future_section={'keep': ['data']}, reduced_motion=True)
    assert client.put('/api/v3/me/prefs', json=prefs).status_code == 200
    prefs['screen_layouts'] = {}
    assert client.put('/api/v3/me/prefs', json=prefs).json() == prefs
    assert client.get('/api/v3/me').json()['prefs'] == prefs


def test_product_drill_period_provider_category_and_acl(monkeypatch, tmp_path):
    from test_platform_api_core import engine as engine_fixture, populated as seed_fixture, user
    # Reuse the existing recorded fact fixture, never a provider request.
    engine = engine_fixture.__wrapped__(tmp_path)
    db_engine = next(engine)
    from apps.api.services import platform_products, platform_snapshots
    monkeypatch.setattr(platform_snapshots, "current_actor", lambda *_: user())
    try:
        seed_fixture.__wrapped__(db_engine)
        with Session(db_engine) as db:
            actor = user()
            data = platform_products.listing(db, actor, period='2026-10-01:2026-10-03', provider='wb', category='Еда')
            assert str(data['period'].since) == '2026-10-01' and str(data['period'].until) == '2026-10-03'
            sku = next(r for r in data['items'] if r['id'] == 'sku')
            assert Decimal(sku['revenue']['value']) == Decimal('300.03')
            assert [r['provider'] for r in sku['channels']] == ['wb']
            assert not any(r['id'] == 'secret' for r in data['items'])
            detail = platform_products.detail(db, actor, 'sku', period='2026-10-01:2026-10-03', provider='wb')
            assert len(detail['daily']) == 3 and {r['provider'] for r in detail['daily']} == {'wb'}
            assert detail['sales_period'] == data['period']
            assert platform_products.listing(db, actor, period='2026-10', category='Нет категории')['items'] == []
            from fastapi import HTTPException
            with pytest.raises(HTTPException) as invalid:
                platform_products.detail(db, actor, 'sku', period='bad')
            assert invalid.value.status_code == 422
            with pytest.raises(HTTPException) as denied:
                platform_products.detail(db, {**user(), 'roles': []}, 'sku', period='2026-10')
            assert denied.value.status_code == 403
    finally:
        try: next(engine)
        except StopIteration: pass


def test_drill_http_contract(core_client, populated):
    response = core_client.get('/v3/products?period=2026-10-01:2026-10-03&provider=wb&category=Еда')
    assert response.status_code == 200, response.text
    assert response.json()['period'] == {'since': '2026-10-01', 'until': '2026-10-03'}
    detail = core_client.get('/v3/products/sku?period=2026-10-01:2026-10-03&provider=wb')
    assert detail.status_code == 200, detail.text
    assert len(detail.json()['daily']) == 3
    assert {row['provider'] for row in detail.json()['daily']} == {'wb'}
    from apps.api.security import actor
    core_client.app.dependency_overrides.pop(actor)
    assert core_client.get('/v3/products?period=2026-10').status_code == 401
    assert core_client.get('/v3/products/sku?period=2026-10').status_code == 401


def test_drill_http_empty_and_invalid_period(core_client):
    assert core_client.get('/v3/products?period=2026-10').json()['items'] == []
    assert core_client.get('/v3/products/missing?period=2026-10').status_code == 404
    assert core_client.get('/v3/products?period=bad').status_code == 422
    assert core_client.get('/v3/products?period=2026-10&provider=bad').status_code == 422


def test_unknown_future_layout_shapes_cannot_break_login_after_rollback():
    from apps.api.domains.platform_v3.schemas import readable_prefs
    value = readable_prefs({'theme': 'dark', 'screen_layouts': {'home': {'blocks': [{'id': 'summary', 'width': 'quarter'}]}},
                            'help_progress': {'home-v1': 'future-status'}, 'object_paths': {'product:x': '//other.example'}})
    prefs = Prefs.model_validate(value)
    assert prefs.theme == 'dark' and prefs.screen_layouts == {} and prefs.object_paths == {} and prefs.help_progress == {}
