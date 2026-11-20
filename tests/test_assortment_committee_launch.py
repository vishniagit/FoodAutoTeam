"""AK3 transaction, authorization, purchasing and dated evidence on SQLite."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from apps.api.committee_launch_models import LaunchMilestone, LaunchPlan, LaunchReview
from apps.api.committee_models import CommitteeDecision
from apps.api.discovery_models import DevelopmentDossier
from apps.api.domains import approvals, supply
from apps.api.domains.platform_v3.tasks import router as tasks_router
from apps.api.models import Audit, Notification, Task, now
from apps.api.opex_models import OpexEntry
from apps.api.report_models import BITS, FactSKUDay
from apps.api.services import autopilot_worker, committee_launch as launch, committee_worker, development, task_transitions, tasks_v2
from apps.api.services.committee_launch_reviews import evidence
from apps.api.services.procurement_conditions import locked
from apps.api.services.sla import utc
from apps.api.workspace_models import PurchaseOrder, Supplier
from test_assortment_committee_ideas import (
    API, PRODUCTS, action, admitted, client, get, idea, open_sitting, person, scores, send, settings, ticket, vote,
)
from procurement_fixtures import register
from test_platform_ops import offline  # noqa: F401


@pytest.fixture
def stand(client):
    client.app.include_router(supply.router)
    client.app.include_router(approvals.router)
    client.app.include_router(tasks_router, prefix='/v3')
    return client


def ballots(client, item_path):
    scores(client, item_path)
    vote(client, item_path, 'chair', 'introduce')
    vote(client, item_path, 'finance', 'introduce')
    return vote(client, item_path, 'buyer', 'introduce')


def introduced(client, *, conditions=None):
    case_path, meeting, item_path = open_sitting(client)
    item = ballots(client, item_path)
    body = ticket(item['version'], conditions=conditions or [])
    decided = send(client, item_path + '/finalize', body)
    assert send(client, item_path + '/finalize', body)['decision']['launch_id'] == decided['decision']['launch_id']
    plan_path = API + '/launches/' + decided['decision']['launch_id']
    return case_path, meeting, item_path, plan_path


def make_sku(client, plan):
    source = get(client, PRODUCTS + '/ideas/' + plan['idea_id'] + '/committee')
    body = {'idea_id': plan['idea_id'], 'idea_version': source['idea_version'],
            'product': {'code': 'AK3.NEW', 'name': 'Сухие завтраки', 'category': 'Завтраки',
                        'price': '240', 'cost': '70', 'stock': 0, 'channels': ['WB']},
            'source_note': 'ТЗ команды', 'price_source_ref': 'Расчёт продавца', 'cost_source_ref': 'КП производителя',
            'idempotency_key': str(uuid4())}
    request = send(client, PRODUCTS + '/launches', body, 'author', status=201)['data']
    path = PRODUCTS + '/launches/' + request['id'] + '/actions'
    for value in ('approve', 'create_draft'):
        request = send(client, path, {'version': request['version'], 'action': value,
                                      'reason': 'Проверено', 'idempotency_key': str(uuid4())}, 'author')['data']
    return request['sku_id']


def set_estimate(client, path, *, batch='100'):
    plan = get(client, path)
    return send(client, path + '/estimate', ticket(plan['version'],
        limits={key: batch if key == 'batch' else '100' for key in launch.ARTICLES}, basis='КП фабрики и смета дизайна'),
        'author', method='PUT')


def test_launch_creation_rollback_acl_and_weekday_milestone(stand, monkeypatch):
    case_path, _, item_path = open_sitting(stand)
    item = ballots(stand, item_path)
    from apps.api.services import platform_tasks
    create = platform_tasks.assortment_milestone
    def fail(*args, **kwargs):
        create(*args, **kwargs)
        raise RuntimeError('fixture: write failed')
    with monkeypatch.context() as patch:
        patch.setattr(platform_tasks, 'assortment_milestone', fail)
        with pytest.raises(RuntimeError):
            send(stand, item_path + '/finalize', ticket(item['version']))
    engine = stand.app.state.engine
    with Session(engine) as db:
        assert not db.scalar(select(LaunchPlan))
        assert not db.scalar(select(CommitteeDecision))
        assert not db.scalar(select(Task).where(Task.source.like('committee_launch_%')))
        assert not db.scalar(select(Audit).where(Audit.action == 'committee.item_finalized'))
    assert get(stand, case_path)['state'] == 'scheduled'
    body = ticket(item['version'])
    decision = send(stand, item_path + '/finalize', body)['decision']
    assert send(stand, item_path + '/finalize', body)['decision'] == decision
    path = API + '/launches/' + decision['launch_id']
    view = get(stand, path)
    assert view['budget']['estimate_version'] == 0
    assert all(line['actual'] is None and line['limit'] is None for line in view['budget']['lines'])
    assert get(stand, path, 'manager')['budget'] is None
    get(stand, path, 'observer', status=404)
    get(stand, path, 'chair', status=404, tenant='other')
    assert get(stand, case_path + '/launch')['id'] == decision['launch_id']
    legacy = idea(stand, 'Историческая идея')
    assert get(stand, PRODUCTS + '/ideas/' + legacy['id'] + '/committee/launch') is None
    sku = next(row for row in view['milestones'] if row['kind'] == 'sku')
    assert sku['assignee'] and sku['due_on']
    request = ticket(sku['version'], due_on=str(date.fromisoformat(sku['due_on']) + timedelta(days=1)),
                     reason='Нужно подтвердить фасовку')
    send(stand, path + '/milestones/sku', request, 'manager', method='PATCH', status=403)
    updated = send(stand, path + '/milestones/sku', request, 'author', method='PATCH')
    assert updated['milestones'][0]['reason'] == request['reason']
    send(stand, path + '/milestones/sku', {**request, 'request_key': str(uuid4())}, 'author', method='PATCH', status=409)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(LaunchPlan)) == 1
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source.like('committee_launch_%'))) == len(launch.MILESTONES)
        assert len(launch.myday(db, person('manager'))) == 1
        card = db.scalar(select(Task).where(Task.source == 'committee_launch_card'))
        notice = db.scalar(select(Notification).where(Notification.kind == 'task.assigned', Notification.object_ref == card.id))
        assert notice.subject == 'manager'
        with pytest.raises(HTTPException, match='срок в плане запуска'):
            tasks_v2.reschedule(db, person('manager'), card, date.fromisoformat(sku['due_on']), card.version)
        with pytest.raises(HTTPException, match='состояние в плане запуска'):
            task_transitions.change_status(db, card, card.version, 'in_progress', mode='manual', source_kind='task.manual_transition')


def test_purchase_guards_budget_overage_versions_and_financial_sources(stand, monkeypatch):
    verification_deadline = (now().date() + timedelta(days=4)).isoformat()
    _, _, _, path = introduced(stand, conditions=[{'description': 'Проверить поставщика', 'stage': 'before_purchase',
        'due_on': verification_deadline, 'assignee_id': 'buyer', 'verifier_id': 'finance'}])
    plan = get(stand, path)
    sku_id = make_sku(stand, plan)
    engine = stand.app.state.engine
    with Session(engine) as db:
        db.add(Supplier(id='factory', tenant_id='test', name='Производство', country='Россия', language='Русский', lead_days=7, moq=1, pack_size=1))
        register(db, 'test', sku_id, 'factory', moq=1, pack=1)
        for key, amount, kind in [('actual', '75', 'opex'), ('payroll', '100', 'salary')]:
            db.add(OpexEntry(id=key, tenant_id='test', day=now().date(), amount=Decimal(amount), category='Макет',
                             note='Смета запуска', kind=kind, created_by='finance'))
        db.commit()
        basis = locked(db, 'test', sku_id, 'factory')
        assert basis['ready']
    order = {'sku_id': sku_id, 'supplier_id': 'factory', 'quantity': 3, 'unit_cost': '80',
             'expected_on': verification_deadline}
    send(stand, '/purchase-orders', order, 'buyer', status=409)
    item_path = API + '/items/' + plan['item_id']
    condition_id = get(stand, item_path)['decision']['conditions'][0]['id']
    condition_path = API + '/conditions/' + condition_id + '/verify'
    send(stand, condition_path, ticket(1, evidence='Проверена выписка', valid_until=verification_deadline), 'finance')
    send(stand, '/purchase-orders', order, 'buyer', status=409)
    plan = set_estimate(stand, path)
    send(stand, path + '/estimate/confirm', ticket(plan['version']), 'chair', status=403)
    plan = send(stand, path + '/estimate/confirm', ticket(plan['version']), 'finance')
    draft = send(stand, '/purchase-orders', order, 'buyer', status=201)
    approved_path = '/purchase-orders/' + draft['id']
    send(stand, approved_path, {'action': 'approve', 'version': draft['version']}, method='PATCH', status=409)
    get(stand, path + '/expense-options', 'manager', status=403)
    assert [row['id'] for row in get(stand, path + '/expense-options', 'finance')] == ['actual']
    send(stand, path + '/expenses', ticket(plan['version'], article='design', source_id='payroll'), 'finance', status=404)
    plan = send(stand, path + '/expenses', ticket(plan['version'], article='design', source_id='actual'), 'finance')
    assert next(line for line in plan['budget']['lines'] if line['article'] == 'design')['actual'] == '75.00'
    requested = send(stand, path + '/overage', ticket(plan['version'], order_id=draft['id'], reason='Пробная партия'), 'buyer')
    approval = requested['budget']['overage_id']
    send(stand, '/approvals/' + approval + '/decision', {'decision': 'approve', 'version': 1}, 'manager', status=404)
    send(stand, '/approvals/' + approval + '/decision', {'decision': 'approve', 'version': 1})
    with monkeypatch.context() as patch:
        patch.setattr(launch, 'local_today', lambda *_: date.fromisoformat(verification_deadline) + timedelta(days=1))
        send(stand, approved_path, {'action': 'approve', 'version': draft['version']}, method='PATCH', status=409)
        expired = get(stand, item_path, 'finance')['decision']['conditions'][0]
        assert expired['status'] == 'expired' and expired['can_verify']
        send(stand, condition_path, ticket(1, evidence='Проверено ещё раз'), 'finance', status=409)
        send(stand, condition_path, ticket(2, evidence='Продлённая выписка'), 'finance')
    send(stand, approved_path, {'action': 'approve', 'version': draft['version']}, method='PATCH')
    budget = get(stand, path)['budget']
    assert budget['orders'][0]['amount'] == '240.00'
    assert next(line for line in budget['lines'] if line['article'] == 'batch')['excess'] == '140.00'
    assert budget['expenses'][0]['id'] == 'actual'
    plan = set_estimate(stand, path, batch='250')
    assert plan['budget']['confirmed_at'] is None and plan['budget']['overage_id'] is None
    send(stand, '/purchase-orders', order, 'buyer', status=409)


def test_launch_commitments_end_at_day_zero(stand, monkeypatch):
    _, _, _, path = introduced(stand)
    plan = get(stand, path)
    sku_id = make_sku(stand, plan)
    engine = stand.app.state.engine
    with Session(engine) as db:
        db.add(Supplier(id='launch-factory', tenant_id='test', name='Производство', country='Россия', language='Русский',
                        status='active', lead_days=7, moq=1, pack_size=1))
        register(db, 'test', sku_id, 'launch-factory', moq=1, pack=1)
        db.commit()
        zone = ZoneInfo(launch.timezone(db, 'test'))
        day_zero = launch.local_today(db, 'test') + timedelta(days=1)
        cutoff = utc(datetime.combine(day_zero, time.min, zone))
    order = {'sku_id': sku_id, 'supplier_id': 'launch-factory', 'quantity': 2, 'unit_cost': '40',
             'expected_on': str(day_zero + timedelta(days=1))}
    proposal = SimpleNamespace(kind='purchase', id='fixture-proposal', tenant_id='test', sku_id=sku_id, payload=order)
    with Session(engine) as db:
        assert autopilot_worker.internal(db, None, proposal, person('chair'), now()) == {
            'state': 'blocked', 'reason': 'committee_purchase_blocked'}
        assert db.scalar(select(PurchaseOrder)) is None
    plan = set_estimate(stand, path)
    plan = send(stand, path + '/estimate/confirm', ticket(plan['version']), 'finance')
    with Session(engine) as db:
        first = autopilot_worker.internal(db, None, proposal, person('chair'), now())
        assert first['order_status'] == 'draft'
        db.commit()
    first_id = first['order_id']
    send(stand, '/purchase-orders/' + first_id, {'action': 'approve', 'version': 1}, method='PATCH')
    draft = send(stand, '/purchase-orders', {**order, 'quantity': 10}, 'buyer', status=201)
    with Session(engine) as db:
        launch_plan = db.get(LaunchPlan, plan['id'])
        stamped = db.scalar(select(Audit).where(Audit.action == 'purchase.changed', Audit.detail['id'].as_string() == first_id))
        assert stamped.detail['launch_plan_id'] == launch_plan.id
        # A historical approval at the start of the local day must be excluded even without the new audit key.
        same_day = PurchaseOrder(tenant_id='test', supplier_id='launch-factory', sku_id=sku_id, quantity=1,
                                 unit_cost=10, expected_on=day_zero, status='approved', approved_by='chair')
        db.add(same_day)
        db.flush()
        db.add(Audit(tenant_id='test', actor='chair', action='purchase.changed', created_at=cutoff,
                     detail={'id': same_day.id, 'action': 'approve'}))
        dossier = DevelopmentDossier(tenant_id='test', title='Запуск', owner='author', creator='author',
                                     request_key='fixture-budget-dossier', stage='launched', sku_id=sku_id)
        db.add(dossier)
        db.flush()
        launch.record_launch(db, person('author'), launch_plan, dossier, day_zero=day_zero)
        db.commit()
        original = evidence(db, launch_plan, 30)
    monkeypatch.setattr(launch, 'local_today', lambda *_: day_zero + timedelta(days=1))
    send(stand, '/purchase-orders/' + draft['id'], {'action': 'approve', 'version': draft['version']}, method='PATCH')
    replenishment = send(stand, '/purchase-orders', {**order, 'quantity': 20}, 'buyer', status=201)
    plan = get(stand, path)
    assert [row['id'] for row in plan['budget']['orders']] == [first_id]
    assert plan['budget']['draft_orders'] == []
    assert next(line for line in plan['budget']['lines'] if line['article'] == 'batch')['committed'] == '80.00'
    send(stand, path + '/overage', ticket(plan['version'], order_id=replenishment['id'], reason='Пополнение'), 'buyer', status=404)
    with Session(engine) as db:
        launch_plan = db.get(LaunchPlan, plan['id'])
        assert evidence(db, launch_plan, 30) == original


def test_sales_guard_and_reviews_with_partial_facts_and_immutable_history(stand, monkeypatch):
    _, _, _, path = introduced(stand, conditions=[{'description': 'Проверить карточку', 'stage': 'before_sales',
        'due_on': (now().date() + timedelta(days=1)).isoformat(), 'assignee_id': 'manager', 'verifier_id': 'finance'}])
    plan = get(stand, path)
    sku_id = make_sku(stand, plan)
    engine = stand.app.state.engine
    actor = person('author')
    monkeypatch.setattr(development, 'blocker', lambda *args, **kwargs: None)
    day_zero = now().date() - timedelta(days=91)
    with Session(engine) as db:
        dossier = DevelopmentDossier(tenant_id='test', title='Завтраки', owner='author', creator='author',
                                     request_key='fixture-dossier', stage='receipt', sku_id=sku_id)
        db.add(dossier)
        db.flush()
        dossier_id = dossier.id
        with pytest.raises(Exception, match='условий'):
            development.advance(db, actor, dossier, 'Продажи подтверждены')
        db.commit()
    item = get(stand, API + '/items/' + plan['item_id'])
    condition_id = item['decision']['conditions'][0]['id']
    send(stand, API + '/conditions/' + condition_id + '/verify', ticket(1, evidence='Публикация проверена'), 'finance')
    with Session(engine) as db:
        with pytest.raises(Exception, match='финансист'):
            development.advance(db, actor, db.get(DevelopmentDossier, dossier_id), 'Продажи подтверждены')
    plan = set_estimate(stand, path)
    send(stand, path + '/estimate/confirm', ticket(plan['version']), 'finance')
    with monkeypatch.context() as patch, Session(engine) as db:
        patch.setattr(launch, 'local_today', lambda *_: day_zero)
        dossier = db.get(DevelopmentDossier, dossier_id)
        development.advance(db, actor, dossier, 'Продажи подтверждены')
        assert dossier.launched_on == str(day_zero)
        db.commit()
    plan = get(stand, path)
    no_data = send(stand, path + '/reviews', ticket(plan['version'], days=30, note='Данные ещё не поступили'), 'finance')
    assert no_data['reviews'][0]['channels'][0]['missing_days'] == {'units': 30, 'revenue': 30, 'margin': 30}
    assert no_data['reviews'][0]['channels'][0]['fact']['units'] is None
    with Session(engine) as db:
        def fact(offset, units, tenant='test'):
            return FactSKUDay(tenant_id=tenant, day=day_zero + timedelta(days=offset), provider='wb', account_id='account',
                sku_id=sku_id, offer='SKU', grain='offer', units=units, revenue=units * 240, profit_known=units * 25,
                complete_mask=sum(BITS[k] for k in ('units', 'revenue', 'profit_known')))
        db.add_all([fact(0, 2), fact(36, 3), fact(78, 4), fact(90, 100), fact(0, 100, 'other')])
        db.commit()
    committee_worker.tick(engine)
    committee_worker.tick(engine)
    body = ticket(plan['version'], days=30, note='Поступили данные')
    send(stand, path + '/reviews', body, 'manager', status=403)
    updated = send(stand, path + '/reviews', body, 'finance')
    send(stand, path + '/reviews', {**body, 'request_key': str(uuid4())}, 'finance')
    seen = {}
    for row in updated['reviews']:
        seen.setdefault(row['days'], row)
    assert {days: Decimal(row['channels'][0]['fact']['units']) for days, row in seen.items()} == {30: 2, 60: 5, 90: 9}
    assert seen[60]['channels'][0]['missing_days']['revenue'] == 58
    assert seen[90]['channels'][0]['fact']['margin'] == '225.00'
    assert seen[90]['end'] == str(day_zero + timedelta(days=89))
    assert len(updated['reviews']) == 4
    final = send(stand, path + '/reviews', ticket(plan['version'], days=30, note='Скорректировать выкладку', decision='improve'), 'finance')
    assert next(row for row in final['milestones'] if row['kind'] == 'review_30')['status'] == 'done'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(LaunchReview)) == 5
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == 'committee.launch_review_due')) == 3
        assert db.scalar(select(LaunchMilestone).where(LaunchMilestone.kind == 'review_30')).due_on == day_zero + timedelta(days=30)


def test_calendar_reschedule_cancel_and_membership(stand):
    settings(stand)
    admitted(stand)
    draft = get(stand, API + '/meetings')['items'][0]
    scheduled = action(stand, draft, 'publish')
    calendar = '/v3/tasks/calendar?month=' + scheduled['starts_at'][:7]
    event = get(stand, calendar, 'manager')['events'][0]
    assert event['status'] == 'scheduled' and event['timezone'] and event['ends_at'] > event['starts_at']
    assert get(stand, calendar, 'observer')['events'] == []
    assert get(stand, calendar, 'manager', tenant='other')['events'] == []
    new_time = (now() + timedelta(days=40)).isoformat()
    moved = action(stand, scheduled, 'reschedule', starts_at=new_time, reason='Недоступен участник')
    assert get(stand, calendar, 'manager')['events'] == []
    moved_calendar = '/v3/tasks/calendar?month=' + moved['starts_at'][:7]
    assert get(stand, moved_calendar, 'manager')['events'][0]['id'] == event['id']
    action(stand, moved, 'cancel', reason='Перенос в следующий цикл')
    assert get(stand, moved_calendar, 'manager')['events'][0]['status'] == 'cancelled'


def test_ak3_migration_up_down(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError
    from historical_operating_schema import AK3_TABLES

    engine = create_engine(f'sqlite:///{tmp_path / "ak3.sqlite"}')
    config = Config('alembic.ini')
    with engine.connect() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'pp1a1b2c3d4e')
        connection.commit()
        assert AK3_TABLES.isdisjoint(inspect(connection).get_table_names())
        command.upgrade(config, 'ak3a1b2c3d4e')
        connection.commit()
        assert AK3_TABLES <= set(inspect(connection).get_table_names())
        assert connection.scalar(text('SELECT version_num FROM alembic_version')) == 'ak3a1b2c3d4e'
        samples = {
            'assortment_launch_reviews': ('days, fingerprint, snapshot, author', "30, 'hash', '{}', 'author'"),
            'assortment_launch_overages': ('estimate_version, fingerprint, amount, details, title, status, version',
                                           "1, 'hash', 100, '{}', 'Смета', 'requested', 1"),
        }
        for table, (columns, values) in samples.items():
            connection.execute(text(f'INSERT INTO {table} (id, tenant_id, plan_id, created_at, updated_at, {columns}) '
                                    f"VALUES ('row', 'test', 'plan', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, {values})"))
            for change in (f'UPDATE {table} SET updated_at = created_at', f'DELETE FROM {table}'):
                with pytest.raises(IntegrityError, match='Launch evidence is append-only'):
                    connection.execute(text(change))
        connection.commit()
        command.downgrade(config, 'pp1a1b2c3d4e')
        connection.commit()
        assert AK3_TABLES.isdisjoint(inspect(connection).get_table_names())
        assert 'supplier_research_shortlists' in inspect(connection).get_table_names()
        assert connection.scalar(text('SELECT version_num FROM alembic_version')) == 'pp1a1b2c3d4e'
        assert not connection.scalar(text("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name LIKE 'assortment_launch_%'"))
    engine.dispose()


def test_agenda_uses_original_supplier_shortlist_after_new_publication(stand):
    from apps.api.supplier_research_models import SupplierResearchShortlist

    settings(stand)
    _, case = admitted(stand)
    engine = stand.app.state.engine

    def publish(revision, name):
        with Session(engine) as db:
            shortlist = SupplierResearchShortlist(tenant_id='test', idea_id=case['idea_id'], idea_version=case['idea_version'],
                brief_id='fixture-brief', brief_version=1, run_id='fixture-run', revision=revision, created_by='buyer',
                request_key=f'shortlist-fixture-{revision}', request_hash='draft',
                entries=[{'candidate_id': 'vendor', 'name': name, 'candidate_version': revision,
                          'rationale': 'Производственная линия', 'evidence': []}])
            db.add(shortlist)
            db.commit()
            return shortlist.id

    first = publish(1, 'Кандидат из версии 1')
    draft = get(stand, API + '/meetings')['items'][0]
    meeting = action(stand, draft, 'publish')
    item_path = API + '/items/' + meeting['agenda'][0]['id']
    publish(2, 'Кандидат из версии 2')
    assert get(stand, item_path, 'manager')['material']['shortlist']['id'] == first
    action(stand, meeting, 'open')
    shortlist = get(stand, item_path, 'manager')['material']['shortlist']
    assert shortlist['revision'] == 1 and shortlist['entries'][0]['name'] == 'Кандидат из версии 1'


def test_launch_amounts_in_explain_follow_the_role_permission(stand):
    from apps.api.domains.platform_v3 import explain as explain_api
    stand.app.include_router(explain_api.router, prefix='/v3')
    _, _, _, path = introduced(stand)
    set_estimate(stand, path)
    today = now().date().isoformat()
    body = {'source': 'new_products', 'metric': 'limit', 'period': {'since': today, 'until': today},
            'filters': {'view': 'launch', 'identity': path.rsplit('/', 1)[-1]}}
    for who in ('chair', 'buyer', 'finance'):
        shown = send(stand, '/v3/explain', body, who)
        assert not shown['hidden'] and Decimal(shown['value']) == Decimal('600'), (who, shown)
    hidden = send(stand, '/v3/explain', body, 'manager')
    assert hidden['hidden'] and hidden['value'] is None and not hidden['formula']
