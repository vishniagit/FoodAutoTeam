"""P13c uses local data and P7, including when live flags are accidentally set."""
from copy import deepcopy
from uuid import uuid4
import socket
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from apps.api import security
from apps.api.autopilot_models import AutopilotPolicy, AutopilotAction
from apps.api.domains.platform_v3 import autopilot as api
from apps.api.domains.platform_v3.actions import router as actions
from apps.api.models import Audit, Rule, SKU, Task, now
from apps.api.mp_action_models import MPAction
from apps.api.marketplace_work_models import MarketplaceFact
from apps.api.services import autopilot, platform_autopilot as service, mp_action_worker
from tests.test_autopilot import engine, USER

ROOT = '/v3/autopilot'


@pytest.fixture(autouse=True)
def no_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('P13c forbids all outbound transport')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.state.engine = engine
    app.state.user = deepcopy(USER)
    app.dependency_overrides[security.actor] = lambda: app.state.user
    app.include_router(api.router, prefix='/v3')
    app.include_router(actions, prefix='/v3')
    with TestClient(app) as value:
        yield value


def body(**changes):
    return {'kind': 'price', 'provider': 'wb', 'version': 0, 'enabled': True,
            'settings': {'max_step_pct': '5'}, **changes}


def proposal(price='104', before='100', **changes):
    return {'target_ref': 'account:42', 'title': 'Изменить цену: Товар', 'blocked': False,
            'approval': False, 'amount': '0', 'reason': 'margin_below_target',
            'snapshot': {'sku_id': 'sku', 'version': 1},
            'payload': {'external_sku': '42', 'price': price, 'discount': '0', 'before': before}, **changes}


@pytest.fixture
def planned(monkeypatch):
    values = [proposal()]
    monkeypatch.setattr(service.autopilot_planning, 'proposals', lambda *args, **kwargs: (deepcopy(values), ''))
    return values


def create_rule(client, **changes):
    response = client.put(ROOT+'/rules/policy', json=body(**changes))
    assert response.status_code == 200, response.text
    return response.json()


def trial(client, rule, **changes):
    response = client.post(ROOT+f"/rules/{rule['id']}/trial", json={'version': rule['version'], **changes})
    assert response.status_code == 200, response.text
    return response.json()


def generate(client, rule, preview):
    return client.post(ROOT+f"/rules/{rule['id']}/drafts", json={'version': rule['version'], 'preview_hash': preview['preview_hash']})


def test_empty_readonly_permissions_and_stock_listing(client, engine):
    statements = []
    def watch(_c, _u, statement, *args): statements.append(statement)
    event.listen(engine, 'before_cursor_execute', watch)
    value = client.get(ROOT+'/rules')
    event.remove(engine, 'before_cursor_execute', watch)
    assert value.status_code == 200 and value.json()['items'] == []
    assert value.json()['accounts'] == [{'id': 'account', 'provider': 'wb', 'label': 'WB'}]
    assert value.headers['cache-control'] == 'no-store'
    assert not any(s.startswith(('UPDATE', 'INSERT', 'DELETE')) for s in statements)
    assert client.get(ROOT+'/decisions').json()['items'] == []
    assert client.get(ROOT+'/signals').json()['items'] == []
    assert client.get(ROOT+'/journal/missing').status_code == 404
    assert client.post(ROOT+'/rules/missing/trial', json={'version': 1}).status_code == 404
    with Session(engine) as db:
        db.add(Rule(tenant_id='one', kind='stock_low', threshold=30))
        db.commit()
    assert client.get(ROOT+'/rules').json()['items'][0]['kind'] == 'stock_low'
    client.app.state.user['roles'] = ['designer']
    for path in ('/rules', '/decisions', '/signals', '/journal/missing'):
        assert client.get(ROOT+path).status_code == 403
    assert client.post(ROOT+'/rules/missing/trial', json={'version': 1}).status_code == 403
    assert client.put(ROOT+'/rules/policy', json=body()).status_code == 403


@pytest.mark.parametrize('changes', [
    {'settings': {}}, {'settings': {'max_step_pct': '25.01'}}, {'settings': {'max_step_pct': '0'}},
    {'settings': {'max_step_pct': 5.0}}, {'settings': {'max_step_pct': 'NaN'}},
    {'version': True}, {'enabled': 1}, {'mode': 'auto'}, {'provider': 'ym'},
    {'settings': {'max_step_pct': '5', 'sku_ids': ['foreign']}},
])
def test_required_strict_threshold_and_scope_no_writes(client, engine, changes):
    assert client.put(ROOT+'/rules/policy', json=body(**changes)).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(AutopilotPolicy)) == 0


def test_rule_configuration_versions_audit_and_manager_rights(client, engine):
    rule = create_rule(client)
    assert rule['enabled'] and rule['version'] == 1
    with Session(engine) as db:
        assert db.get(AutopilotPolicy, rule['id']).mode == 'drafts'
        assert db.scalar(select(Audit.id).where(Audit.action == 'autopilot.draft_rule_saved'))
    assert client.put(ROOT+'/rules/policy', json=body()).status_code == 409
    changed = create_rule(client, version=1, enabled=False)
    assert changed['version'] == 2 and not changed['enabled']
    assert client.post(ROOT+f"/rules/{rule['id']}/trial", json={'version': 1}).status_code == 409
    client.app.state.user['roles'] = ['marketplace_manager']
    assert client.get(ROOT+'/rules').json()['can_configure'] is False
    assert client.get(ROOT+'/rules').json()['can_decide'] is True
    assert client.put(ROOT+'/rules/policy', json=body(version=2)).status_code == 403
    client.app.state.user['tenant_id'] = 'foreign'
    assert client.get(ROOT+'/rules').json()['items'] == []
    assert client.get(ROOT+'/rules').json()['accounts'] == []
    assert client.post(ROOT+f"/rules/{rule['id']}/trial", json={'version': 2}).status_code == 404


def test_trial_has_no_writes_and_revalidates_source(client, engine, planned):
    rule = create_rule(client)
    before = []
    def watch(_c, _u, statement, *args): before.append(statement)
    event.listen(engine, 'before_cursor_execute', watch)
    preview = trial(client, rule)
    event.remove(engine, 'before_cursor_execute', watch)
    assert not any(s.startswith(('UPDATE', 'INSERT', 'DELETE')) for s in before)
    assert preview['external_requests'] == 0
    assert preview['items'][0]['before'] == {'price': '100', 'discount': 0}
    assert preview['items'][0]['after'] == {'price': '104', 'discount': 0}
    planned[0]['payload']['price'] = '103'
    assert generate(client, rule, preview).status_code == 409
    assert client.get(ROOT+'/decisions').json()['items'] == []


def test_threshold_blocks_even_approval_candidates(client, engine, planned):
    planned[:] = [proposal('106', approval=True), proposal('105', target_ref='account:43'),
                  proposal('104', target_ref='account:44', approval=True, reason='price_step_exceeded')]
    rule = create_rule(client)
    preview = trial(client, rule)
    assert [item['eligible'] for item in preview['items']] == [False, True, False]
    result = generate(client, rule, preview)
    assert result.status_code == 201 and len(result.json()['items']) == 1
    assert result.json()['items'][0]['payload']['autopilot']['target_ref'] == 'account:43'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(AutopilotAction)) == 0


@pytest.mark.parametrize('live', [False, True])
def test_unconfirmed_drafts_never_touch_transport_and_are_idempotent(client, engine, planned, monkeypatch, live):
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', str(live).lower())
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', 'price,reply,content,card_update')
    rule = create_rule(client)
    preview = trial(client, rule)
    factory = Mock(side_effect=AssertionError('Executor must not be constructed'))
    for _ in range(2):
        result = generate(client, rule, preview)
        assert result.status_code == 201, result.text
        mp_action_worker.tick(engine, executor_factory=factory)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(MPAction)) == 1
        assert db.scalar(select(MPAction.status)) == 'draft'
    assert not factory.called
    assert autopilot.scan_tick(engine)['failed'] == 0
    assert not factory.called


def test_human_manager_confirmation_dry_run_and_journal(client, engine, planned):
    rule = create_rule(client)
    action = generate(client, rule, trial(client, rule)).json()['items'][0]
    client.app.state.user = {'id': 'manager', 'roles': ['marketplace_manager'], 'tenant_id': 'one'}
    row = client.get(ROOT+'/decisions', params={'rule_id': rule['id'], 'provider': 'wb', 'kind': 'price'}).json()['items'][0]
    assert row['id'] == action['id']
    assert row['preview']['before'] == {'price': '100', 'discount': '0'}
    assert row['preview']['after'] == {'price': '104', 'discount': '0'}
    assert row['request'] == row['response'] == {}
    assert client.post(ROOT+f"/rules/{rule['id']}/drafts", json={'version': 1, 'preview_hash': 'a'*64}).status_code == 403
    response = client.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1})
    assert response.status_code == 200 and response.json()['confirmed_by'] == 'manager'
    factory = Mock(side_effect=AssertionError('Dry run must not use transport'))
    mp_action_worker.tick(engine, executor_factory=factory)
    journal = client.get(ROOT+'/journal/'+action['id']).json()
    assert journal['item']['status'] == 'dry_run_ok'
    assert journal['readback'] is None and 'Сухой прогон' in journal['readback_reason']
    assert [e['action'] for e in journal['events']] == ['mp_action.draft', 'mp_action.confirmed', 'mp_action.dry_run_ok']
    assert not factory.called
    assert client.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1}).status_code == 409


def test_queue_filters_cursor_tenant_and_cancel(client, engine, planned):
    planned.append(proposal('103', target_ref='account:43'))
    rule = create_rule(client)
    result = generate(client, rule, trial(client, rule)).json()
    assert len(result['items']) == 2 and result['batch_id']
    page = client.get(ROOT+'/decisions', params={'limit': 1}).json()
    assert page['next_cursor']
    next_page = client.get(ROOT+'/decisions', params={'limit': 1, 'cursor': page['next_cursor']}).json()
    assert page['items'][0]['id'] != next_page['items'][0]['id']
    assert client.get(ROOT+'/decisions', params={'provider': 'ozon', 'cursor': page['next_cursor']}).status_code == 422
    assert client.get(ROOT+'/decisions', params={'rule_id': 'other'}).json()['items'] == []
    assert client.get(ROOT+'/decisions', params={'provider': 'ozon'}).json()['items'] == []
    versions = {item['id']: item['version'] for item in result['items']}
    client.app.state.user['id']='independent-reviewer'
    assert client.post('/v3/actions/batches/'+result['batch_id']+'/confirm', json={'versions': versions}).status_code == 200
    identity = result['items'][0]['id']
    assert client.post('/v3/actions/'+identity+'/cancel', json={'version': 2}).status_code == 200
    client.app.state.user['tenant_id'] = 'two'
    assert client.get(ROOT+'/decisions').json()['items'] == []
    assert client.get(ROOT+'/journal/'+identity).status_code == 404


def test_stock_config_core_history_trial_and_deduplicated_tasks(client, engine):
    payload = {'version': 0, 'enabled': True, 'threshold': 1000, 'schedule_minutes': 0,
               'source_note': 'Пополнять запас', 'idempotency_key': str(uuid4())}
    response = client.put(ROOT+'/rules/stock', json=payload)
    assert response.status_code == 200, response.text
    rule = response.json()
    preview = trial(client, rule)
    assert preview['items'][0]['eligible']
    created = generate(client, rule, preview)
    assert created.status_code == 201 and created.json()['tasks_created'] == 1, created.text
    second = generate(client, rule, trial(client, rule))
    assert second.json()['tasks_created'] == 0
    assert client.get(ROOT+'/signals').json()['items'][0]['source'] == 'stock_low'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 1
        assert rule_config_history(db, rule['id']) == 2


def rule_config_history(db, identity):
    from apps.api.rule_config_models import RuleConfigEvidence
    return db.scalar(select(func.count()).select_from(RuleConfigEvidence).where(RuleConfigEvidence.rule_id == identity))


def test_disabled_rule_cannot_generate(client, planned):
    rule = create_rule(client, enabled=False)
    assert generate(client, rule, trial(client, rule)).status_code == 409


def test_real_planner_missing_economics_and_dangerous_price_are_blocked(client):
    rule = create_rule(client)
    preview = trial(client, rule)
    assert preview['items'] and not any(item['eligible'] for item in preview['items'])
    assert generate(client, rule, preview).json()['items'] == []


def test_content_creates_instrumented_task_not_incomplete_card(client, engine, planned):
    planned[:] = [proposal(payload={'card_id': 'card', 'title': 'Товар', 'description': 'Состав'}, reason='content_ready')]
    rule = create_rule(client, kind='content')
    preview = trial(client, rule)
    assert preview['items'][0]['kind'] == 'task' and preview['items'][0]['eligible']
    created = generate(client, rule, preview)
    assert created.status_code == 201 and created.json()['tasks_created'] == 1, created.text
    assert generate(client, rule, trial(client, rule)).json()['tasks_created'] == 0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(MPAction)) == 0
        assert db.scalar(select(Task.source)) == 'autopilot.content'


def test_reply_requires_a_known_before_snapshot_and_uses_p7(client, engine, planned):
    planned[:] = [proposal(reason='reply_ready', snapshot={'account_id': 'account'},
        payload={'source_id': 'review', 'text': 'Спасибо за отзыв!'})]
    rule = create_rule(client, kind='reply')
    missing = trial(client, rule)
    assert not missing['items'][0]['eligible']
    with Session(engine) as db:
        db.add(MarketplaceFact(tenant_id='one', account_id='account', kind='reviews', source_id='review',
            external_sku='42', day=now().date(), category='review', raw={'answer': {'text': ''}},
            payload_hash='review', job_id='local'))
        db.commit()
    ready = trial(client, rule)
    assert ready['items'][0]['eligible']
    result = generate(client, rule, ready)
    assert result.status_code == 201, result.text
    assert result.json()['items'][0]['kind'] == 'review_reply'
    assert result.json()['items'][0]['preview']['before'] == {'text': ''}


def test_scheduler_creates_only_p7_drafts_even_with_live_flags(client, engine, planned, monkeypatch):
    rule = create_rule(client)
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'true')
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', 'price')
    result = autopilot.scan_tick(engine)
    assert result['created'] == 1 and result['failed'] == 0, result
    with Session(engine) as db:
        assert db.scalar(select(MPAction.status)) == 'draft'
        assert db.scalar(select(func.count()).select_from(AutopilotAction)) == 0
        assert db.get(AutopilotPolicy, rule['id']).mode == 'drafts'
    factory = Mock(side_effect=AssertionError('No transport'))
    mp_action_worker.tick(engine, executor_factory=factory)
    assert not factory.called


def test_real_price_sources_generate_the_expected_four_percent_change(client, engine):
    from apps.api.workspace_models import ProductPolicy
    from tests.ms7_fixture import fact
    with Session(engine) as db:
        db.scalar(select(ProductPolicy)).price_floor = 52
        db.get(SKU, 'sku').cost = 20
        fact(db, 'one', 'sku', commission=100, logistics=10, ads=50, storage=10)
        db.commit()
    rule = create_rule(client)
    ready = trial(client, rule)
    assert ready['items'][0]['eligible'], ready
    assert ready['items'][0]['after'] == {'price': '104', 'discount': 0}
    assert len(generate(client, rule, ready).json()['items']) == 1


def test_draft_and_audit_rollback_together(client, engine, planned, monkeypatch):
    rule = create_rule(client)
    preview = trial(client, rule)
    def fail(*args, **kwargs):
        raise RuntimeError('Synthetic failed audit')
    monkeypatch.setattr(service, 'log', fail)
    with pytest.raises(RuntimeError, match='Synthetic failed audit'):
        generate(client, rule, preview)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(MPAction)) == 0
        assert db.scalar(select(Audit.id).where(Audit.action == 'mp_action.draft')) is None


def test_deferred_decision_deduplicates_and_rechecks_on_moscow_date(client, engine, planned, monkeypatch):
    from datetime import datetime, date, timezone
    from apps.api.models import Notification
    from apps.api.services import autopilot_deferral, notification_inbox

    at = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(autopilot_deferral, 'now', lambda: at)
    rule = create_rule(client)
    entry = generate(client, rule, trial(client, rule)).json()['items'][0]
    path = ROOT + '/decisions/' + entry['id']
    command = {'version': entry['version'], 'until': '2026-11-30', 'reason': 'Сверяем цену'}
    assert client.post(ROOT+'/decisions/missing/defer', json=command).status_code == 404
    assert client.post(path+'/defer', json={**command, 'until': '2026-11-29'}).status_code == 422
    assert client.post(path+'/defer', json=command).json()['status'] == 'deferred'
    assert client.post(path+'/defer', json=command).status_code == 409
    assert client.get(ROOT+'/decisions').json()['items'] == []
    visible = client.get(ROOT+'/decisions?status=deferred').json()['items']
    assert [(row['id'], row['deferred_until']) for row in visible] == [(entry['id'], '2026-11-30')]
    assert client.post(f"/v3/actions/{entry['id']}/confirm", json={'version': visible[0]['version']}).status_code == 409
    assert autopilot_deferral.tick(engine, datetime(2026, 11, 29, 20, 59, tzinfo=timezone.utc))['returned'] == 0

    planned[0] = proposal(price='103')
    assert generate(client, rule, trial(client, rule)).json()['items'] == []
    scheduled = datetime(2026, 11, 29, 21, tzinfo=timezone.utc)
    monkeypatch.setattr(notification_inbox, 'now', lambda: scheduled)
    assert autopilot_deferral.tick(engine, scheduled) == {'returned': 0, 'obsolete': 1}
    history = client.get(ROOT+'/journal/'+entry['id']).json()
    assert history['item']['status'] == 'obsolete'
    deferred = next(e for e in history['events'] if e['action'] == 'mp_action.deferred')
    assert deferred['deferred_until'] == '2026-11-30' and deferred['reason'] == 'Сверяем цену'

    replacement = generate(client, rule, trial(client, rule)).json()['items'][0]
    new_path = ROOT + '/decisions/' + replacement['id']
    command['version'] = replacement['version']
    deferred = client.post(new_path+'/defer', json=command).json()
    assert autopilot_deferral.tick(engine, scheduled) == {'returned': 1, 'obsolete': 0}
    assert autopilot_deferral.tick(engine, scheduled) == {'returned': 0, 'obsolete': 0}
    current = client.get(ROOT+'/decisions?status=draft').json()['items'][0]
    assert current['id'] == replacement['id'] and current['returned_at']
    assert client.post(new_path+'/return', json={'version': deferred['version']}).status_code == 409
    with Session(engine) as db:
        notice = db.scalar(select(Notification).where(Notification.kind == autopilot_deferral.NOTICE))
        assert notice.subject == USER['id'] and notice.role == 'personal'
        personal = [item for item in notification_inbox.listing(db, USER)['items'] if item['id'] == notice.id]
        assert personal[0]['href'] == '/autopilot?tab=queue&action='+replacement['id']
        assert all(item['id'] != notice.id for item in notification_inbox.listing(db, {**USER, 'id': 'someone-else'})['items'])
        assert date.fromisoformat(current['deferred_until']) == date(2026, 11, 30)


def test_early_return_checks_permissions_and_audits_actor(client, planned):
    rule = create_rule(client)
    entry = generate(client, rule, trial(client, rule)).json()['items'][0]
    path = ROOT + '/decisions/' + entry['id']
    command = {'version': entry['version'], 'until': '2099-01-01'}
    client.app.state.user['roles'] = ['designer']
    assert client.post(path+'/defer', json=command).status_code == 403
    client.app.state.user['roles'] = ['head']
    deferred = client.post(path+'/defer', json=command).json()
    client.app.state.user['roles'] = ['marketplace_manager']
    returned = client.post(path+'/return', json={'version': deferred['version']})
    assert returned.status_code == 200 and returned.json()['status'] == 'draft'
    history = client.get(ROOT+'/journal/'+entry['id']).json()['events']
    assert any(event['action'] == 'mp_action.draft' and event['early_return'] and event['actor'] for event in history)


def test_manual_price_becomes_obsolete_after_new_local_snapshot(client, engine):
    from datetime import timedelta

    at = now()
    with Session(engine) as db:
        db.add(MPAction(id='manual-price', tenant_id=USER['tenant_id'], kind='price', provider='wb',
            subject='Цена товара', payload={'external_sku': '42', 'before': {'price': '100', 'discount': 0}},
            preview={}, status='draft', created_by=USER['id'], created_at=at-timedelta(hours=1)))
        db.add(MarketplaceFact(tenant_id=USER['tenant_id'], account_id='account', kind='prices',
            external_sku='42', source_id='ux4-local-price', day=at.date(), category='price',
            raw={'sizes': [{'price': 102}], 'discount': 0}, payload_hash='fixture', job_id='fixture',
            updated_at=at))
        db.commit()
    path = ROOT + '/decisions/manual-price'
    deferred = client.post(path+'/defer', json={'version': 1, 'until': '2099-01-01'}).json()
    returned = client.post(path+'/return', json={'version': deferred['version']})
    assert returned.status_code == 200, returned.text
    assert returned.json()['status'] == 'obsolete'
    assert 'локальном снимке' in returned.json()['error']
