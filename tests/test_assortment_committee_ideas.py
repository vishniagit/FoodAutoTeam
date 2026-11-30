"""AK12 flow and authorization through the V3 routes, on SQLite."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import Session

from apps.api.ai_job_models import IdeaResearchRun
from apps.api.approval_policy_models import ApprovalExecution, ApprovalPolicy
from apps.api.committee_models import COMMITTEE_TABLES, CommitteeDecision, CommitteeVote
from apps.api.committee_schemas import DEFAULT_WEIGHTS
from apps.api.domains.platform_v3 import router
from apps.api.models import Audit, Base, now
from apps.api.security import actor
from apps.api.services import notification_inbox
from apps.api.services.committee_views import myday
from apps.api.workspace_models import Employee, Idea
from test_platform_ops import offline  # noqa: F401

API = '/v3/assortment-committee'
SETTINGS = '/v3/settings/assortment-committee'
PRODUCTS = '/v3/new-products'
STAFF = {
    'chair': ['head'], 'finance': ['finance'], 'buyer': ['buyer'], 'manager': ['marketplace_manager'],
    'analyst': ['analyst'], 'author': ['product_manager'], 'deputy': ['head'], 'observer': ['viewer'],
    'admin': ['admin'],
}
TITLES = {
    'chair': 'Ольга, руководитель', 'finance': 'Мария, финансы', 'buyer': 'Сергей, закупки',
    'manager': 'Анна, менеджер', 'analyst': 'Илья, аналитик', 'author': 'Елена, продакт',
    'deputy': 'Денис, заместитель', 'observer': 'Наблюдатель', 'admin': 'Администратор',
}


def person(identity='chair', tenant='test'):
    return {'id': identity, 'roles': STAFF[identity], 'tenant_id': tenant}


def seed_staff(db, tenant='test', subjects=None):
    subjects = subjects or {key: key for key in STAFF}
    for key, subject in subjects.items():
        db.add(Employee(id=key, subject=subject, tenant_id=tenant, roles=STAFF[key], name=TITLES[key]))
    db.commit()


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.include_router(router)
    engine = create_engine(f'sqlite:///{tmp_path / "committee.sqlite"}')
    Base.metadata.create_all(engine)
    app.state.engine = engine

    def authenticated(request: Request):
        identity = request.headers.get('test-person')
        if identity not in STAFF:
            raise HTTPException(401)
        return person(identity, request.headers.get('test-tenant', 'test'))

    app.dependency_overrides[actor] = authenticated
    with Session(engine) as db:
        seed_staff(db)
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def auth(identity='chair', tenant='test'):
    return {'test-person': identity, 'test-tenant': tenant}


def ticket(expected_version, **fields):
    return {'expected_version': expected_version, 'request_key': str(uuid4()), **fields}


def send(client, path, body=None, who='chair', method='POST', status=200, tenant='test'):
    response = client.request(method, path, json=body, headers=auth(who, tenant))
    assert response.status_code == status, response.text
    return response.json()


def get(client, path, who='chair', status=200, tenant='test'):
    return send(client, path, who=who, method='GET', status=status, tenant=tenant)


def policy(quorum=3, **changes):
    return {'members': [
        {'employee_id': 'chair', 'chair': True, 'deputy_id': 'deputy'}, {'employee_id': 'finance'},
        {'employee_id': 'buyer'}, {'employee_id': 'manager'}, {'employee_id': 'analyst', 'voting': False},
        {'employee_id': 'author', 'voting': False},
    ], 'secretary_id': 'author', 'quorum': quorum, **changes}


def settings(client, version=0, **changes):
    return send(client, SETTINGS, ticket(version, policy=policy(**changes)), method='PUT')


def idea(client, title='Гранола с малиной'):
    return send(client, PRODUCTS + '/ideas', {'title': title, 'concept': 'Новая линейка завтраков',
        'price': '250', 'cost': '42.29', 'min_margin_pct': '26', 'category': 'Завтраки'}, 'author', status=201)['data']


def case_path(idea_id):
    return PRODUCTS + f'/ideas/{idea_id}/committee'


SOURCE = 'https://example.test/research'
REPORT = {
    'summary': 'Рынок завтраков', 'market': {'summary': 'Выбор по фасовке и составу'},
    'shelf_price': {'low_rub': 190, 'high_rub': 320, 'typical_rub': 255, 'source_urls': [SOURCE]},
    'competitors': [{'name': 'Завтрак с ягодами', 'marketplace': 'wb', 'price_rub': 245, 'weight': '250 г', 'source_url': SOURCE}],
    'economics': {'lines': [{'kind': 'raw', 'label': 'Сырьё', 'amount_rub': 42.29, 'basis': 'our_data'}]},
    'risks': [{'kind': 'labeling', 'text': 'Проверить состав и маркировку'}],
    'verdict': {'decision': 'check', 'reason': 'Проверить сырьё'}, 'opened_pages': [{'url': SOURCE, 'title': 'Исследование'}],
}
SCENARIO = {
    'channel': 'wb', 'scenario': 'base', 'seller_revenue': '240', 'purchase': '42.29', 'packaging': '9',
    'delivery': '10', 'marketplace_fees': '31', 'ads': '12', 'returns': '4', 'tax': '7', 'fixed_cost': '1000',
    'basis': 'Смета финансиста 42.29',
}


def seed_report(engine, idea_id, version, *, report=None, status='done'):
    with Session(engine) as db:
        v = IdeaResearchRun(tenant_id='test', idea_id=idea_id, idea_version=version, job_id=str(uuid4()),
            requested_by='author', finance=True, finance_numbers=['42.29'], snapshot={}, report=REPORT if report is None else report,
            status=status, sources=[{'url': SOURCE, 'title': 'Наблюдение'}], finished_at=now())
        db.add(v)
        db.flush()
        identity = v.id
        db.commit()
        return identity


def triaged(client, title='Гранола с малиной'):
    created = idea(client, title)
    path = case_path(created['id'])
    current = get(client, path)
    if not current['managed']:
        send(client, path + '/triage', ticket(0, action='enroll'))
    current = send(client, path + '/triage', ticket(1, action='submit'), 'author')
    current = send(client, path + '/triage', ticket(current['version'], action='approve',
        due_at=(now() + timedelta(days=3)).isoformat()))
    return path, current


def admitted(client, title='Гранола с малиной', conflict='', report=True):
    path, current = triaged(client, title)
    engine = client.app.state.engine
    if report:
        ref = seed_report(engine, current['idea_id'], current['idea_version'])
    else:
        return path, current
    market = send(client, path + '/market-review', ticket(current['version'], research_ref=ref,
        conclusion='Цены проверены', critical_blocker=False, price_verified=True, conflict_disclosure=conflict,
        risks='Проверить срок годности', packaging='Пакет 250 г'), 'analyst', method='PUT')
    finance = send(client, path + '/finance-review', ticket(market['version'], research_ref=ref,
        conclusion='Смета проверена, закупка 42.29 ₽', confirmed=True, scenarios=[SCENARIO]), 'finance', method='PUT')
    return path, send(client, path + '/filter', ticket(finance['version'], outcome='pass', reason='Рынок и маржа подтверждены'), 'author')


def action(client, meeting, value, who='chair', **fields):
    return send(client, f"{API}/meetings/{meeting['id']}/actions",
        ticket(meeting['version'], action=value, **fields), who)


def open_sitting(client, *, quorum=3, conflict=''):
    settings(client, quorum=quorum)
    path, case = admitted(client, conflict=conflict)
    weekly = get(client, API + '/meetings')['items'][0]
    assert weekly['state'] == 'draft' and weekly['agenda'][0]['idea_id'] == case['idea_id']
    scheduled = action(client, weekly, 'publish', 'author')
    assert scheduled['state'] == 'scheduled'
    opened = action(client, scheduled, 'open')
    return path, opened, f"{API}/items/{opened['agenda'][0]['id']}"


def read_item(client, path, actor='chair'):
    return get(client, path, actor)


def vote(client, path, who, choice, status=200, **extra):
    item = read_item(client, path, who)
    return send(client, path + '/vote', ticket(item['version'], choice=choice, comment='Оценил текущую версию',
        **extra), who, method='PUT', status=status)


def scores(client, path):
    item = read_item(client, path)
    payload = {key: {'score': 4, 'basis': 'Материалы IR23', 'benchmark': 'Пройден порог', 'comment': 'Основание проверено'}
        for key in DEFAULT_WEIGHTS}
    return send(client, path + '/scores', ticket(item['version'], scores=payload), method='PUT')


def test_settings_and_empty_acl(client):
    assert client.get(API + '/meetings').status_code == 401
    get(client, SETTINGS, 'manager', status=403)
    defaults = get(client, SETTINGS)
    assert defaults['version'] == 0 and defaults['recommended']
    assert defaults['default_voting_seats'] == 4
    assert defaults['policy']['quorum'] == 3 and defaults['policy']['weekday'] == 1
    assert defaults['policy']['local_time'] == '11:00:00'
    assert defaults['policy']['introduce_at'] == 75 and defaults['policy']['rework_at'] == 55
    assert get(client, API + '/meetings', 'manager')['items'] == []
    assert get(client, API + '/eligible')['items'] == []
    assert get(client, API + '/intake', 'finance')['items'] == []
    get(client, API + '/intake', 'manager', status=403)
    for values in [policy(quorum=5), policy(weights={'demand': 100}), policy(introduce_at=55), policy(members=[])]:
        send(client, SETTINGS, ticket(0, policy=values), method='PUT', status=422)
    result = settings(client, quorum=2, require_finance=False)
    assert result['version'] == 1 and not result['recommended'] and result['policy']['quorum'] == 2
    send(client, SETTINGS, ticket(0, policy=policy()), method='PUT', status=409)
    assert get(client, SETTINGS, tenant='other')['recommended']
    unavailable = now() + timedelta(days=4)
    send(client, API + '/meetings', ticket(0, starts_at=unavailable.isoformat()), 'admin', status=403)
    created = send(client, API + '/meetings', ticket(0, starts_at=unavailable.isoformat()), status=201)
    assert created['extraordinary']
    get(client, API + '/meetings/' + created['id'], 'manager', status=404)


def test_admission_versions_permissions_replay_and_staleness(client, monkeypatch):
    monkeypatch.setenv('ASSORTMENT_COMMITTEE_TENANTS', 'test')
    new = idea(client)
    path = case_path(new['id'])
    initial = get(client, path, 'author')
    assert initial['managed'] and initial['state'] == 'draft'
    request = ticket(1, action='submit')
    pending = send(client, path + '/triage', request, 'author')
    assert send(client, path + '/triage', request, 'author')['version'] == pending['version']
    send(client, path + '/triage', {**request, 'reason': 'Другое тело'}, 'author', status=409)
    get(client, path, 'manager', 404)
    send(client, path + '/triage', ticket(pending['version'], action='approve'), 'admin', status=403)
    send(client, '/v3/new-products/ideas/' + new['id'], {'version': new['version'], 'action': 'approve'}, method='PATCH', status=422)
    ready = send(client, path + '/triage', ticket(pending['version'], action='approve',
        due_at=(now() + timedelta(days=3)).isoformat()))
    assert ready['state'] == 'research_pending'
    assert ready['idea_version'] == initial['idea_version']
    assert get(client, API + '/intake', 'finance')['items'][0]['idea_id'] == new['id']
    get(client, path, 'finance', tenant='other', status=404)
    engine = client.app.state.engine
    seed_report(engine, new['id'], 999)
    seed_report(engine, new['id'], new['version'], status='failed')
    assert get(client, path)['research_ref'] is None
    ref = seed_report(engine, new['id'], new['version'], report={'bad': 'invalid'})
    send(client, path + '/market-review', ticket(ready['version'], research_ref=ref, conclusion='Проверили',
        critical_blocker=False, price_verified=True), 'finance', method='PUT', status=403)
    send(client, path + '/market-review', ticket(ready['version'], research_ref=ref, conclusion='Проверили',
        critical_blocker=False, price_verified=True), 'analyst', method='PUT', status=422)
    send(client, path + '/filter', ticket(ready['version'], outcome='pass', reason='Неполные материалы'), 'author', status=422)
    seed_report(engine, new['id'], new['version'])
    edited = send(client, path + '/concept', ticket(ready['version'], title='Новая гранола',
        concept='Изменили гипотезу и фасовку'), 'author', method='PUT')
    assert edited['state'] == 'draft' and edited['idea_version'] == new['version'] + 1
    assert edited['research_ref'] is None and edited['changed']


def test_quorum_tie_revote_and_frozen_policy(client):
    path, meeting, item_path = open_sitting(client)
    settings(client, version=1, quorum=4, rework_at=60)
    scored = scores(client, item_path)
    assert scored['score'] == 80 and scored['recommendation'] == 'introduce'
    get(client, item_path, 'observer', status=404)
    assert get(client, API + '/meetings', 'manager')['items'][0]['id'] == meeting['id']
    view = read_item(client, item_path, 'manager')
    assert view['material']['finance_hidden'] and not view['material']['scenarios']
    assert '42.29' not in str(view) and 'margin' not in view['scores']
    assert get(client, PRODUCTS + '/idea/' + view['idea_id'], 'manager', status=403)
    vote(client, item_path, 'analyst', 'introduce', status=403)
    vote(client, item_path, 'chair', 'introduce')
    vote(client, item_path, 'finance', 'introduce')
    second = vote(client, item_path, 'finance', 'rework', special_opinion='Отложить до сезонного окна', include_opinion=True)
    assert second['my_vote']['revision'] == 2
    vote(client, item_path, 'buyer', 'reject')
    hidden = read_item(client, item_path, 'manager')
    assert hidden['votes'] == [] and hidden['my_vote'] is None
    result = send(client, item_path + '/finalize', ticket(hidden['version']))
    assert result['decision']['outcome'] == 'rework'
    assert result['decision']['quorum']['minimum'] == 3
    assert result['decision']['quorum']['counts'] == {'introduce': 1, 'rework': 1, 'reject': 1}
    assert get(client, path)['state'] == 'rework'
    closed = action(client, meeting, 'close')
    protocol_path = f"{API}/meetings/{meeting['id']}/protocol"
    protocol = get(client, protocol_path)
    assert len(protocol['items'][0]['votes']) == 4
    assert any(v['special_opinion'] == 'Отложить до сезонного окна' for v in protocol['items'][0]['votes'])
    assert protocol['meeting']['policy_version'] == 1
    assert protocol['meeting']['policy']['rework_at'] == 55
    assert '42.29' not in str(get(client, protocol_path, 'manager'))
    get(client, protocol_path, 'manager', status=404, tenant='other')
    action(client, closed, 'amend_protocol', reason='Уточнена редакция протокола')
    latest = get(client, protocol_path)
    assert latest['previous_revision'] == 1 and latest['content_hash'] != protocol['content_hash']
    assert get(client, protocol_path + '?revision=1')['content_hash'] == protocol['content_hash']


@pytest.mark.parametrize('absent', ['head', 'finance', 'number'])
def test_no_quorum_moves_without_decision(client, absent):
    path, meeting, item_path = open_sitting(client, quorum=4 if absent == 'number' else 3)
    for who in ('chair', 'finance', 'buyer', 'manager'):
        selection = 'abstain' if who == {'head': 'chair', 'finance': 'finance', 'number': 'manager'}[absent] else 'introduce'
        last = vote(client, item_path, who, selection)
    moved = send(client, item_path + '/finalize', ticket(last['version']))
    assert moved['state'] == 'postponed' and moved['decision'] is None
    assert get(client, path)['state'] == 'eligible'
    assert action(client, meeting, 'close')['state'] == 'closed'


def test_replacements_before_open_conflict_and_research_stale(client):
    settings(client)
    path, case = admitted(client, conflict='Автор заинтересован в поставщике')
    draft = get(client, API + '/meetings')['items'][0]
    draft = action(client, draft, 'replace', replacements=['chair'])
    scheduled = action(client, draft, 'publish')
    settings(client, version=1, quorum=2)
    opened = action(client, scheduled, 'open', 'deputy')
    assert opened['policy_version'] == 2
    assert any(person['chair'] and person['substitute'] for person in opened['members'])
    item_path = API + '/items/' + opened['agenda'][0]['id']
    assert not read_item(client, item_path)['can_finalize']
    vote(client, item_path, 'deputy', 'introduce')
    ref = seed_report(client.app.state.engine, case['idea_id'], case['idea_version'])
    assert ref != case['research_ref']
    stale_item = read_item(client, item_path)
    assert stale_item['changed'] and not stale_item['can_vote']
    send(client, item_path + '/vote', ticket(stale_item['version'], choice='reject', comment='Старый отчёт'),
        'deputy', method='PUT', status=409)
    action(client, opened, 'close', 'deputy')
    assert get(client, path)['state'] == 'rework'


def test_author_conflict_recusal_and_failed_filter(client):
    policy_with_author = policy(quorum=2)
    next(seat for seat in policy_with_author['members'] if seat['employee_id'] == 'author')['voting'] = True
    send(client, SETTINGS, ticket(0, policy=policy_with_author), method='PUT')
    path, case = admitted(client, conflict='Автор владеет долей в поставщике')
    meeting = action(client, get(client, API + '/meetings')['items'][0], 'publish')
    meeting = action(client, meeting, 'open')
    item_path = API + '/items/' + meeting['agenda'][0]['id']
    vote(client, item_path, 'author', 'introduce', status=422)
    assert vote(client, item_path, 'author', 'recuse')['my_vote']['choice'] == 'recuse'
    path, current = triaged(client, 'Продукт вне категории')
    rejected = send(client, path + '/filter', ticket(current['version'], outcome='fail', reason='Рыночный риск'), 'author')
    assert rejected['state'] == 'rejected' and rejected['filter_result'] == 'fail'


def permit(db, row, kind='idea', tenant='demo', route=None):
    from apps.api.models import Approval
    from apps.api.services import approval_objects as objects
    from apps.api.services.approval_gates import bind_approval, requirements

    required = requirements(db, tenant, kind, row)
    a = Approval(tenant_id=tenant, title='Проверка', description='', requester='head', requester_roles=['head'],
                 template_id='template', route=route or required['required_roles'], mode=required['mode'],
                 object_type=kind, object_id=row.id, object_version=row.version,
                 snapshot=objects.snapshot(kind, row), status='approved')
    db.add(a); db.flush(); bind_approval(db, a, required)
    db.flush()
    return a


def test_launch_condition_approval_gate_and_concurrent_finalize(client):
    path, meeting, item_path = open_sitting(client, quorum=2)
    current = get(client, path)
    engine = client.app.state.engine
    with Session(engine) as db:
        db.add(ApprovalPolicy(tenant_id='test', object_type='idea', enabled=True, roles=['head'],
            mode='sequential', threshold_roles=[], version=1))
        db.commit()
    launch_body = {'idea_id': current['idea_id'], 'idea_version': current['idea_version'],
        'product': {'code': 'AK12-NEW', 'name': 'Тест SKU', 'category': 'Еда', 'price': '200', 'cost': '45', 'stock': 0},
        'source_note': 'Бриф команды', 'price_source_ref': 'Расчёт цены', 'cost_source_ref': 'КП производителя',
        'idempotency_key': str(uuid4())}
    send(client, PRODUCTS + '/launches', launch_body, 'author', status=409)
    scores(client, item_path)
    vote(client, item_path, 'chair', 'introduce')
    last = vote(client, item_path, 'finance', 'introduce')
    condition = {'description': 'Цена сырья не выше 50 ₽ за штуку', 'assignee_id': 'buyer', 'verifier_id': 'finance',
                 'stage': 'before_sku', 'due_on': (now() + timedelta(days=2)).date().isoformat()}
    send(client, item_path + '/finalize', ticket(last['version'], conditions=[condition]), status=409)
    with Session(engine) as db:
        source = db.get(Idea, current['idea_id'])
        permit(db, source, tenant='test')
        db.commit()

    def finalize_once(_):
        return client.post(item_path + '/finalize', json=ticket(last['version'], conditions=[condition]), headers=auth())

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(finalize_once, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409], [r.text for r in responses]
    winner = next(r.json() for r in responses if r.status_code == 200)
    assert winner['decision']['outcome'] == 'introduce'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(CommitteeDecision)) == 1
        assert db.scalar(select(func.count()).select_from(ApprovalExecution)) == 1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'committee.item_finalized')) == 1
        assert 'Назначено' in str(notification_inbox.listing(db, person('manager'), state='all'))
        assert myday(db, person('observer')) == []
        assert 'Комитет принял решение' in str(myday(db, person('manager')))
    condition_id = winner['decision']['conditions'][0]['id']
    launch_body['idea_version'] = get(client, path)['idea_version']
    send(client, PRODUCTS + '/launches', launch_body, 'author', status=409)
    verify = ticket(1, evidence='КП завода от 20.11, 47 ₽')
    send(client, f'{API}/conditions/{condition_id}/verify', verify, 'manager', status=403)
    send(client, f'{API}/conditions/{condition_id}/verify', verify, 'finance')
    send(client, PRODUCTS + '/launches', launch_body, 'author', status=201)
    action(client, meeting, 'close')


def test_alembic_up_down(tmp_path):
    from alembic import command
    from alembic.config import Config

    engine = create_engine(f'sqlite:///{tmp_path / "migration.sqlite"}')
    config = Config('alembic.ini')
    names = {model.__tablename__ for model in COMMITTEE_TABLES}
    with engine.connect() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 't24a1b2c3d4e')
        assert names.isdisjoint(inspect(connection).get_table_names())
        connection.commit()
        command.upgrade(config, 'ak12a1b2c3d4')
        assert names <= set(inspect(connection).get_table_names())
        assert 'committee_managed' in {column['name'] for column in inspect(connection).get_columns('ideas')}
        connection.commit()
        command.downgrade(config, 't24a1b2c3d4e')
        assert names.isdisjoint(inspect(connection).get_table_names())
        assert 'committee_managed' not in {column['name'] for column in inspect(connection).get_columns('ideas')}


def test_agenda_selection_reschedule_cancel_and_reminder(client, monkeypatch):
    from apps.api.services import committee_worker
    from apps.api.models import Notification
    from apps.api.services.sla import utc

    settings(client)
    _, first = admitted(client, 'Чай с фруктами')
    _, second = admitted(client, 'Мюсли с черникой')
    draft = get(client, API + '/meetings')['items'][0]
    edit_path = f"{API}/meetings/{draft['id']}/agenda"
    send(client, edit_path, ticket(draft['version'], case_ids=[first['case_id']]), 'manager', status=404)
    selected = send(client, edit_path, ticket(draft['version'], case_ids=[first['case_id']]), 'author')
    assert [item['idea_id'] for item in selected['agenda']] == [first['idea_id']]
    later = now() + timedelta(days=3)
    moved = action(client, selected, 'reschedule', starts_at=later.isoformat(), reason='Встреча команды')
    scheduled = action(client, moved, 'publish')
    assert [entry['idea_id'] for entry in get(client, API + '/eligible')['items']] == [second['idea_id']]
    from datetime import datetime
    before = utc(datetime.fromisoformat(scheduled['starts_at'])) - timedelta(minutes=5)
    monkeypatch.setattr(committee_worker, 'now', lambda: before)
    engine = client.app.state.engine
    assert committee_worker.tick(engine)['reminders'] == 1
    assert committee_worker.tick(engine)['reminders'] == 0
    with Session(engine) as db:
        notices = list(db.scalars(select(Notification).where(Notification.kind == 'committee.reminder')))
        assert len(notices) == len(scheduled['members'])
        assert all(notice.subject and notice.resolved_at is None for notice in notices)
    cancelled = action(client, scheduled, 'cancel', reason='Потребовалась повторная проверка')
    assert cancelled['state'] == 'cancelled'
    assert {row['idea_id'] for row in get(client, API + '/eligible')['items']} == {first['idea_id'], second['idea_id']}
    with Session(engine) as db:
        assert all(row.resolved_at for row in db.scalars(select(Notification).where(
            Notification.kind == 'committee.reminder')))
