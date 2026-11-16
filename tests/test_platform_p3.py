"""P3: task screen contracts, authoritative transitions, prefs and live ACL."""
from datetime import timedelta
from types import SimpleNamespace
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit, Task, now
from apps.api.security import actor
from apps.api.task_transition_models import TaskTransitionFact
from test_platform_api_core import client, engine, offline, populated, user, create_body  # noqa: F401


def test_filter_options_auth_empty_and_current_visibility(client, populated, engine):
    options = client.get('/v3/tasks/filters').json()
    assert options['assignees'] == [{'value': 'employee', 'label': 'Менеджер'}]
    assert options['sources'] == [{'value': 'manual', 'label': 'Поставлена вручную'}]
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get('/v3/tasks/filters').json() == {'assignees': [], 'sources': [], 'people': []}
    assert client.get('/v3/tasks?assignee_id=employee').json()['total'] == 0
    client.app.dependency_overrides.pop(actor)
    assert client.get('/v3/tasks/filters').status_code == 401


def test_transition_rights_empty_version_and_audit(client, populated, engine):
    assert client.post('/v3/tasks/missing/transition', json={'version': 1, 'status': 'done'}).status_code == 404
    assert client.post('/v3/tasks/task/transition', json={'version': 1, 'status': 'done'}).status_code == 422
    assert client.get('/v3/tasks/task').json()['allowed_transitions'] == ['in_progress', 'cancelled']
    changed = client.post('/v3/tasks/task/transition', json={'version': 1, 'status': 'in_progress'})
    assert changed.status_code == 200, changed.text
    assert changed.json()['version'] == 2
    assert client.post('/v3/tasks/task/transition', json={'version': 1, 'status': 'waiting'}).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(TaskTransitionFact).where(TaskTransitionFact.task_id == 'task')).to_status == 'in_progress'
        assert db.scalar(select(Audit).where(Audit.action == 'task.status_changed')).detail['to'] == 'in_progress'
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert client.post('/v3/tasks/task/transition', json={'version': 2, 'status': 'waiting'}).status_code == 200
    assert client.get('/v3/tasks/task').json()['allowed_transitions'] == []
    assert client.post('/v3/tasks/task/transition', json={'version': 3, 'status': 'in_progress'}).status_code == 403
    assert client.post('/v3/tasks/task/transition', json={'version': 3, 'status': 'done'}).status_code == 403
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager', identity='someone')
    assert client.get('/v3/tasks/task').json()['allowed_transitions'] == []
    assert client.post('/v3/tasks/task/transition', json={'version': 3, 'status': 'cancelled'}).status_code == 403
    client.app.dependency_overrides.pop(actor)
    assert client.post('/v3/tasks/task/transition', json={'version': 3, 'status': 'cancelled'}).status_code == 401


def test_overdue_assignee_pagination_and_calendar_filters(client, populated, engine):
    with Session(engine) as db:
        for i in range(3):
            db.add(Task(tenant_id='pa1', title=f'Просроченная {i}', role='marketplace_manager', source='manual',
                        assignee_id='employee', due_at=now()-timedelta(days=1)))
        db.commit()
    first = client.get('/v3/tasks?overdue=true&assignee_id=employee&limit=2').json()
    assert first['total'] == 3 and len(first['items']) == 2 and first['next_cursor']
    assert all(row['bucket'] == 'overdue' for row in first['items'])
    assert client.get('/v3/tasks', params={'cursor': first['next_cursor'], 'limit': 2}).status_code == 422
    page = client.get('/v3/tasks', params={'overdue': True, 'assignee_id': 'employee', 'limit': 2, 'cursor': first['next_cursor']}).json()
    assert len(page['items']) == 1
    assert client.get('/v3/tasks?assignee_id=other-employee').json()['total'] == 0
    board = client.get('/v3/tasks/board?overdue=true').json()
    assert sum(c['total'] for c in board['columns']) == 3


def test_day_blocks_and_task_counts_reuse_old_home_service(client, populated, engine):
    from apps.api.services.tasks_v2 import queue
    for role in ('head', 'marketplace_manager', 'designer'):
        client.app.dependency_overrides[actor] = lambda r=role: user(r)
        response = client.get('/v3/myday')
        assert response.status_code == 200, response.text
        day = response.json()
        with Session(engine) as db:
            old = queue(db, user(role), limit=1)
        assert day['task_counts'] == {'total': old['total'], 'overdue': old['buckets']['overdue']}
        assert ('finance' in day['visible_blocks']) == (role == 'head')
        assert ('sales' in day['visible_blocks']) == (role != 'designer')


def test_task_events_identifiers_only_current_acl(client, populated, engine, monkeypatch):
    from apps.api.domains.platform_v3 import events
    request = SimpleNamespace(app=client.app)
    monkeypatch.setattr(events, 'actor', lambda *_: user('head'))
    rows = [row for row in events.snapshot(request, now()-timedelta(minutes=1)) if row[0] == 'task_changed']
    assert len(rows) == 1
    assert rows[0][3] == {'id': 'task', 'version': 1}
    monkeypatch.setattr(events, 'actor', lambda *_: user('designer'))
    assert not [row for row in events.snapshot(request, now()-timedelta(minutes=1)) if row[0] == 'task_changed']


def test_task_preferences_typed_roundtrip():
    import pytest
    from pydantic import ValidationError
    from apps.api.domains.platform_v3.schemas import Prefs
    prefs = Prefs(tasks={'view': 'calendar', 'scope': 'mine', 'overdue': True, 'assignee_id': 'employee', 'source': 'manual'})
    assert Prefs.model_validate(prefs.model_dump()).tasks.view == 'calendar'
    for value in ({'view': 'table'}, {'scope': 'other'}, {'source': 'x'*61}, {'status': 'unknown'}):
        with pytest.raises(ValidationError): Prefs(tasks=value)
    # A neighboring package can already have saved its section's preferences.
    shared = Prefs(future_section={'view': 'table', 'current': {'filters': {'q': 'чай'}}})
    assert shared.model_dump()['future_section']['current']['filters']['q'] == 'чай'


def test_p3_openapi_contracts():
    from apps.api.main import app
    schema = app.openapi()
    for path, method in [('/v3/tasks/filters', 'get'), ('/v3/tasks/{identity}/transition', 'post')]:
        assert schema['paths'][path][method]['responses']['200']['content']['application/json']['schema']['$ref']
    assert 'allowed_transitions' in schema['components']['schemas']['TaskItem']['properties']


def test_cold_myday_reuses_published_monthly_pnl(client, populated, monkeypatch):
    published = client.get('/v3/pnl?months=2026-10')
    assert published.status_code == 200
    from apps.api.services import pnl
    def forbidden(*_): raise AssertionError('Monthly P&L is already published; do not calculate it again')
    monkeypatch.setattr(pnl, 'report', forbidden)
    day = client.get('/v3/myday')
    assert day.status_code == 200, day.text
    assert day.json()['pnl']['month'] == '2026-10'


def test_myday_matches_recorded_p1_snapshot_on_the_same_facts(client, engine, monkeypatch):
    import json
    from pathlib import Path
    from datetime import date
    from decimal import Decimal
    from apps.api.marketplace_work_models import MarketplaceAccount
    from apps.api.report_models import FactSKUDay, FACT_METRICS, BITS
    from apps.api.services import platform_myday, pnl
    snapshot = json.loads(Path('apps/platform/src/lab/fixtures/real/snapshot.json').read_text())
    sales = snapshot['sales_last30']
    since, until = date.fromisoformat(sales['since']), date.fromisoformat(sales['until'])
    with Session(engine) as db:
        for provider in sales['providers']:
            key = provider['provider']
            db.add(MarketplaceAccount(id=key, tenant_id='pa1', provider=key, account_key='one', label=key, secret_ref='unused'))
            for offset in range(60):
                day = since-timedelta(days=30)+timedelta(days=offset)
                part = 'current' if day >= since else 'previous'
                last = day == (until if part == 'current' else since-timedelta(days=1))
                values = {key: Decimal(0) for key in FACT_METRICS}
                values['revenue'] = Decimal(1)  # Deliberately different accrual basis.
                values['revenue_operational'] = Decimal(provider[part]['net']) if last else Decimal(0)
                values['units'] = Decimal(provider[part]['units']) if last else Decimal(0)
                values['returns_amount'] = Decimal(provider[part]['returns_amount']) if last else Decimal(0)
                values['returns'] = Decimal(provider[part]['returns']) if last else Decimal(0)
                db.add(FactSKUDay(tenant_id='pa1', provider=key, account_id=key, day=day, grain='provider', offer='', complete_mask=sum(BITS.values()), **values))
        db.commit()
        monkeypatch.setattr(pnl, 'report', lambda *_: snapshot['pnl_2026_10'])
        day = platform_myday.myday(db, user(), 'head')
    assert Decimal(day['sales']['current']['revenue']['value']) == Decimal(sales['total']['current']['net'])
    assert Decimal(day['sales']['current']['units']['value']) == sales['total']['current']['units']
    assert Decimal(day['sales']['current']['average_price']['value']) == Decimal(sales['total']['current']['average'])
    assert next(row for row in day['pnl']['totals'] if row['key'] == 'before_tax')['draft_amount'] == '1143283.67'
