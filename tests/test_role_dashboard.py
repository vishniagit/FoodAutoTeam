from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event, insert, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api import security
from apps.api.domains import role_dashboard
from apps.api.main import visible_tasks
from apps.api.models import Base, SKU, Task
from apps.api.services import role_dashboard as service
from apps.api.workspace_models import ContentCard, FinanceLine, Supplier

AT = datetime(2030, 1, 15, 12, tzinfo=timezone.utc)


@pytest.fixture
def dashboard(monkeypatch):
    monkeypatch.setattr(service, 'now', lambda: AT)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for role in security.ROLES:
            db.add(Task(id=role, tenant_id='one', role=role, title=role, status='open', due_at=AT-timedelta(hours=1)))
        db.add(Task(id='foreign', tenant_id='two', role='buyer', title='FOREIGN SECRET', due_at=AT))
        for tenant in ['one', 'two']:
            db.add(SKU(id=tenant, tenant_id=tenant, code=tenant, name=tenant, category='manual', stock=1, price=Decimal('99.99'), cost=1))
            db.add(ContentCard(tenant_id=tenant, sku_id=tenant, channel='WB', title=tenant, description='PRIVATE', facts={}))
            db.add(Supplier(tenant_id=tenant, name=tenant, country='manual', language='ru', lead_days=7, moq=1, pack_size=1))
        db.commit()
    app = FastAPI()
    app.state.engine = engine
    app.include_router(role_dashboard.router)
    user = {'id': 'test', 'tenant_id': 'one', 'roles': ['buyer'], 'demo': False}
    app.dependency_overrides[security.actor] = lambda: user

    @app.get('/tasks')
    def tasks(actor=Depends(security.require('tasks.read')), db=Depends(security.db_session)):
        return [{'id': t.id, 'status': t.status} for t in visible_tasks(db, actor)]

    with TestClient(app) as client:
        yield client, engine, user
    engine.dispose()


@pytest.mark.parametrize('role', security.ROLES)
def test_all_roles_match_visible_tasks_and_actual_domain_permissions(dashboard, role):
    client, _, user = dashboard
    user['roles'] = [role]
    response = client.get('/role-dashboard')
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    data = response.json()
    visible = client.get('/tasks').json()
    assert data['cards'][0]['value'] == len(visible)
    assert data['actions_total'] == len(visible)
    assert {a['id'] for a in data['actions']} <= {t['id'] for t in visible}
    assert len(data['actions']) == min(8, len(visible))
    assert 4 <= len(data['cards']) <= 6
    for card in data['cards']:
        assert card['trend'] is None and card['trend_missing_reason']
    codes = {c['code'] for c in data['cards']}
    if 'finance.read' in security.permissions(user):
        assert {'revenue', 'profit'} <= codes
    else:
        assert not {'revenue', 'profit'} & codes
    if role == 'viewer':
        assert codes == {'active_tasks', 'overdue_tasks', 'waiting_tasks', 'done_tasks', 'catalog_current'}
    if role == 'buyer':
        assert {'orders_active', 'suppliers_found'} <= codes
        assert next(c for c in data['cards'] if c['code'] == 'suppliers_found')['value'] == 1
    if role == 'designer':
        assert {'content_pending', 'design_pending'} <= codes
        assert next(c for c in data['cards'] if c['code'] == 'content_pending')['value'] == 1
    assert 'PRIVATE' not in response.text and 'FOREIGN' not in response.text


def test_tenant_switch_and_removed_financial_permission(dashboard, monkeypatch):
    client, _, user = dashboard
    user.update(tenant_id='two', roles=['head'])
    monkeypatch.setitem(security.PERMISSIONS, 'head', security.PERMISSIONS['head']-{'finance.read', 'content.read', 'ideas.read'})
    data = client.get('/role-dashboard').json()
    assert data['cards'][0]['value'] == 1
    assert [a['id'] for a in data['actions']] == ['foreign']
    assert not {'revenue', 'profit', 'content_pending', 'idea_drafts'} & {c['code'] for c in data['cards']}


def test_empty_sources_have_missing_reasons_not_placeholder_zero(dashboard):
    client, _, user = dashboard
    user['tenant_id'] = 'empty'
    data = client.get('/role-dashboard').json()
    assert all(c['value'] is None and c['missing_reason'] for c in data['cards'])
    assert data['actions'] == [] and data['actions_total'] == 0
    assert all(c['updated_at'] is None for c in data['cards'])


def test_snapshot_deadline_boundaries_actions_limit_and_query_budget(dashboard):
    client, engine, user = dashboard
    user['roles'] = ['buyer']
    with Session(engine) as db:
        db.execute(delete(Task))
        for i in range(12):
            db.add(Task(id=f'{i:02}', tenant_id='one', role='buyer', title=str(i), due_at=AT+timedelta(seconds=i-1), status='open', updated_at=AT))
        db.add(Task(id='done', tenant_id='one', role='buyer', title='done', status='done', due_at=AT-timedelta(days=90), updated_at=AT-timedelta(days=90)))
        db.add(Task(id='waiting', tenant_id='one', role='buyer', title='waiting', status='waiting', due_at=AT))
        db.commit()
    statements = []

    def capture(_, __, statement, ___, ____, _____):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)

    event.listen(engine, 'before_cursor_execute', capture)
    try:
        data = client.get('/role-dashboard').json()
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    cards = {c['code']: c for c in data['cards']}
    assert cards['active_tasks']['value'] == 13
    assert cards['overdue_tasks']['value'] == 1
    assert cards['waiting_tasks']['value'] == 1
    assert cards['done_tasks']['value'] == 1
    assert cards['done_tasks']['basis'] == 'current_status_snapshot_not_completion_history'
    assert [a['id'] for a in data['actions']] == ['00', '01', 'waiting', '02', '03', '04', '05', '06']
    assert data['actions'][0]['overdue'] and not data['actions'][1]['overdue']
    assert len(statements) == 4
    assert any('LIMIT' in s for s in statements)


def add_finance(engine):
    with Session(engine) as db:
        for identity, tenant, day, article, amount in [
            ('revenue', 'one', AT.date()-timedelta(days=6), 'revenue', '100.01'),
            ('cost', 'one', AT.date(), 'cost', '-30.02'),
            ('old', 'one', AT.date()-timedelta(days=7), 'revenue', '9000'),
            ('future', 'one', AT.date()+timedelta(days=1), 'revenue', '8000'),
            ('foreign', 'two', AT.date(), 'revenue', '7000'),
        ]:
            db.add(FinanceLine(id=identity, tenant_id=tenant, batch_id='synthetic', source_id=identity,
                sku_id=tenant, day=day, channel='manual', account='manual', article=article,
                amount=Decimal(amount), quantity=1, updated_at=AT))
        db.commit()


def test_pnl_reuses_semantic_service_exact_money_date_bounds_and_missing_cost(dashboard):
    client, engine, user = dashboard
    user['roles'] = ['finance']
    add_finance(engine)
    cards = {c['code']: c for c in client.get('/role-dashboard').json()['cards']}
    assert cards['revenue']['value'] == '100.01'
    # Revenue and cost are on different days: semantic P&L truthfully marks missing cost.
    assert cards['profit']['value'] is None and cards['profit']['missing_reason'] == 'cost_missing'
    with Session(engine) as db:
        db.get(FinanceLine, 'cost').day = AT.date()-timedelta(days=6)
        db.commit()
    cards = {c['code']: c for c in client.get('/role-dashboard').json()['cards']}
    assert cards['profit']['value'] == '69.99'
    assert cards['profit']['source'] == 'finance_lines:build_pnl'
    assert cards['profit']['updated_at'] == AT.isoformat()


def test_finance_row_bound_rejects_partial_totals_and_dashboard_is_read_only(dashboard, monkeypatch):
    client, engine, user = dashboard
    user['roles'] = ['finance']
    add_finance(engine)
    monkeypatch.setattr(service, 'MAX_ROWS', 1)
    with Session(engine) as db:
        original = [(t.id, t.version) for t in db.scalars(select(Task))]
    data = client.get('/role-dashboard').json()
    assert all(c['value'] is None and c['missing_reason'] == 'row_limit_exceeded' for c in data['cards'][-2:])
    with Session(engine) as db:
        assert [(t.id, t.version) for t in db.scalars(select(Task))] == original


def test_required_permission_is_enforced_on_api(dashboard, monkeypatch):
    client, _, _ = dashboard
    monkeypatch.setitem(security.PERMISSIONS, 'buyer', security.PERMISSIONS['buyer']-{'tasks.read'})
    assert client.get('/role-dashboard').status_code == 403


def test_multi_role_visibility_and_anonymous_request(dashboard):
    client, _, user = dashboard
    user['roles'] = ['buyer', 'designer']
    data = client.get('/role-dashboard').json()
    assert data['cards'][0]['value'] == 2
    assert {a['id'] for a in data['actions']} == {'buyer', 'designer'}
    assert not {'revenue', 'profit'} & {c['code'] for c in data['cards']}
    client.app.dependency_overrides.clear()
    assert client.get('/role-dashboard').status_code == 401


def test_large_unrelated_catalog_does_not_limit_financial_subset(dashboard):
    client, engine, user = dashboard
    user['roles'] = ['finance']
    add_finance(engine)
    with Session(engine) as db:
        db.get(FinanceLine, 'cost').day = AT.date()-timedelta(days=6)
        db.execute(insert(SKU), [{'tenant_id': 'one', 'code': f'unrelated-{i}', 'name': 'Unrelated',
            'category': 'manual', 'stock': 1, 'price': 9000, 'cost': 8000} for i in range(service.MAX_ROWS+1)])
        db.commit()
    statements = []
    def capture(_, __, statement, ___, ____, _____):
        if statement.lstrip().upper().startswith('SELECT') and 'FROM skus' in statement:
            statements.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        cards = {c['code']: c for c in client.get('/role-dashboard').json()['cards']}
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    assert cards['revenue']['value'] == '100.01' and cards['profit']['value'] == '69.99'
    assert len(statements) == 1 and 'skus.id IN' in statements[0] and 'skus.tenant_id' in statements[0]
    assert 'skus.cost' not in statements[0] and 'skus.channels' not in statements[0]


@pytest.mark.parametrize('over_limit', [False, True])
def test_no_catalog_query_without_usable_finance_lines(dashboard, monkeypatch, over_limit):
    client, engine, user = dashboard
    user['roles'] = ['finance']
    if over_limit:
        add_finance(engine)
        monkeypatch.setattr(service, 'MAX_ROWS', 1)
    statements = []
    def capture(_, __, statement, ___, ____, _____):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        cards = client.get('/role-dashboard').json()['cards'][-2:]
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    reason = 'row_limit_exceeded' if over_limit else 'no_source_records'
    assert all(c['value'] is None and c['missing_reason'] == reason for c in cards)
    assert not any('FROM skus' in statement for statement in statements)


@pytest.mark.parametrize('sku_id', ['two', 'missing'])
def test_missing_or_foreign_finance_sku_remains_unresolved(dashboard, sku_id):
    client, engine, user = dashboard
    user['roles'] = ['finance']
    with Session(engine) as db:
        db.add(FinanceLine(tenant_id='one', batch_id='synthetic', source_id='unresolved', sku_id=sku_id,
            day=AT.date(), channel='manual', account='manual', article='revenue', amount=Decimal('100.01'), quantity=1))
        db.commit()
    assert all(c['value'] is None and c['missing_reason'] == 'unresolved_ledger'
        for c in client.get('/role-dashboard').json()['cards'][-2:])
