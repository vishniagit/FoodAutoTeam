"""Receiver and freshness acceptance on an isolated SQLite fixture."""
import json
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import main
from apps.api.models import Audit, Notification, SKU, Task, now
from apps.api.pnl_models import PnlMonth
from apps.api.queue_models import WorkerCycle
from apps.api.security import actor
from apps.api.services import onec_stock
from apps.api.shipment_models import ShipmentPlan
from apps.api.warehouse_stock_models import OnecStockAttempt, WarehouseStockSnapshot
from apps.worker import cycle
from test_platform_api_core import client, engine, offline, user  # noqa: F401

PUSH = '/integrations/onec/stock'
SETTINGS = '/v3/settings/onec-stock'


def current_day():
    return now().astimezone(onec_stock.MSK).date()


def payload(**overrides):
    return {'as_of': str(current_day()), 'rows': [{'warehouse': 'Склад', 'code': 'KNOWN', 'quantity': 12}], **overrides}


def headers(key, **extra):
    return {'X-Integration-Key': key, **extra}


def issue(client):
    return client.post(SETTINGS + '/key').json()['key']


def result(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()['code'] == code
    assert any('а' <= c <= 'я' for c in response.json()['detail' if status >= 400 else 'message'].lower())
    return response.json()


@pytest.mark.parametrize(('code', 'body'), [
    ('invalid_fields', lambda: payload(rows=[])),
    ('invalid_fields', lambda: payload(rows=[{'article': 'KNOWN', 'stock': 12}])),
    ('invalid_fields', lambda: payload(rows=[{'code': 'KNOWN', 'quantity': 'не число'}])),
    ('invalid_fields', lambda: payload(rows=[{'code': 'KNOWN', 'quantity': '1.0001'}])),
    ('invalid_fields', lambda: payload(rows=[{'code': 'KNOWN', 'quantity': 2, 'name': '\x00'}])),
    ('invalid_fields', lambda: payload(as_of='18.11.2026')),
    ('invalid_stock', lambda: payload(rows=[{'code': '  ', 'quantity': 2}])),
    ('future_date', lambda: payload(as_of=str(current_day()+timedelta(days=1)))),
])
def test_schema_failures_are_russian_and_record_only_valid_metadata(client, code, body):
    key = issue(client)
    content = body()
    result(client.post(PUSH, json=content, headers=headers(key)), 422, code)
    attempt, = client.get(SETTINGS).json()['attempts']
    assert attempt['code'] == code and attempt['key_prefix'] == key[:10]
    assert attempt['row_count'] == len(content['rows']) and attempt['size_bytes'] > 0
    assert attempt['as_of'] == (None if content['as_of'] == '18.11.2026' else content['as_of'])


def test_http_failures_and_logs_do_not_expose_payload_or_key(client, engine, monkeypatch, caplog):
    result(client.post(PUSH, json=payload()), 401, 'missing_key')
    result(client.post(PUSH, json=payload(), headers=headers('foreign')), 404, 'receiver_unconfigured')
    revoked = issue(client)
    key = issue(client)
    result(client.post(PUSH, json=payload(), headers=headers(revoked)), 401, 'revoked_key')
    result(client.post(PUSH, json=payload(), headers=headers(key + 'bad')), 401, 'invalid_key')
    result(client.post(PUSH, content=b'{}', headers=headers(key, **{'Content-Type': 'text/plain'})),
           415, 'unsupported_media_type')
    result(client.post(PUSH, content='{"name":"Склад"}'.encode('cp1251'), headers=headers(key)),
           422, 'invalid_encoding')
    marker = 'SENSITIVE-PAYLOAD-MARKER'
    result(client.post(PUSH, content=('{"broken":"' + marker).encode(), headers=headers(key)),
           422, 'invalid_json')
    monkeypatch.setattr(main.app.state, 'request_body_limit', 1024, raising=False)
    result(client.post(PUSH, content=b' ' * 1025, headers=headers(key)), 413, 'payload_too_large')

    def forbid(_request):
        raise HTTPException(403, 'Источник запроса запрещён')

    with monkeypatch.context() as peer:
        peer.setattr(main, 'enforce_peer_limit', forbid)
        result(client.post(PUSH, json=payload(), headers=headers(key)), 403, 'request_forbidden')
    journal = client.get(SETTINGS).json()['attempts']
    assert [row['code'] for row in journal] == [
        'request_forbidden', 'payload_too_large', 'invalid_json', 'invalid_encoding', 'unsupported_media_type', 'revoked_key']
    assert journal[1]['size_bytes'] == 1025
    assert journal[-1]['key_prefix'] == revoked[:10]
    with Session(engine) as db:
        anonymous = list(db.scalars(select(OnecStockAttempt).where(OnecStockAttempt.tenant_id.is_(None))))
        assert {row.code for row in anonymous} == {'missing_key', 'receiver_unconfigured', 'invalid_key'}
        assert all(row.key_prefix is None for row in anonymous)
        audits = list(db.scalars(select(Audit.detail)))
    evidence = json.dumps([journal, audits], ensure_ascii=False) + caplog.text
    assert all(value not in evidence for value in (key, revoked, marker))


def test_idempotence_partial_warnings_isolation_and_no_month_lock(client, engine):
    day = current_day()-timedelta(days=2)
    with Session(engine) as db:
        for tenant in ('pa1', 'other'):
            db.add(SKU(tenant_id=tenant, code='KNOWN', name='Товар', category='Тест', stock=7, price=100, cost=50))
        db.add(PnlMonth(tenant_id='pa1', month=day.replace(day=1), status='closed', closed_snapshot={'total': 10}))
        db.commit()
    key = issue(client)
    items = [{'warehouse': '', 'code': 'KNOWN', 'name': 'Товар', 'quantity': 12},
             {'code': 'UNMAPPED', 'quantity': 8}]
    data = payload(rows=items, as_of=str(day))
    utf8_bom = json.dumps(data | {'dry_run': True}, ensure_ascii=False).encode('utf-8-sig')
    preview = result(client.post(PUSH, content=utf8_bom, headers=headers(key)), 200, 'dry_run')
    assert preview['dry_run'] and preview['warehouses'][0]['name'] == 'Склад'
    utf16 = json.dumps(data | {'dry_run': True}, ensure_ascii=False).encode('utf-16')
    result(client.post(PUSH, content=utf16, headers=headers(key)), 200, 'dry_run')
    assert client.get(SETTINGS).json()['last_load'] is None
    first = result(client.post(PUSH, json=data, headers=headers(key)), 200, 'received_with_warnings')
    assert first['matched'] == 1 and first['unmatched'][0]['code'] == 'UNMAPPED'
    assert any('сопоставления' in warning for warning in first['warnings'])
    repeated = result(client.post(PUSH, json=data | {'rows': items[::-1]}, headers=headers(key)), 200, 'already_received')
    assert repeated['snapshot_id'] == first['snapshot_id'] and repeated['unchanged']
    current = result(client.post(PUSH, json=payload(), headers=headers(key)), 200, 'received')
    heartbeat = client.get(SETTINGS).json()['freshness']['last_received_at']
    older = result(client.post(PUSH, json=data, headers=headers(key)), 200, 'already_received')
    assert older['historical_replay'] and older['snapshot_id'] == first['snapshot_id']
    result(client.post(PUSH, json=payload(as_of=str(day)), headers=headers(key)), 409, 'older_snapshot')
    data = client.get(SETTINGS).json()
    assert data['last_load']['rows'] == data['last_load']['articles'] == 1
    assert data['last_load']['total'] == '12' and data['last_load']['loaded_at'].endswith(('Z', '+00:00'))
    assert data['freshness']['last_received_at'] == heartbeat and data['snapshot']['id'] == current['snapshot_id']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(WarehouseStockSnapshot)) == 2
        assert dict(db.execute(select(SKU.tenant_id, SKU.stock)).all()) == {'pa1': 12, 'other': 7}
        assert db.scalar(select(PnlMonth.closed_snapshot)) == {'total': 10}


def test_conflict_rolls_back_snapshot_and_records_attempt(client, engine, monkeypatch):
    key = issue(client)

    def conflict(db, *_args, **_kwargs):
        db.add(SKU(tenant_id='pa1', code='NOT-APPLIED', name='Товар', category='Тест', stock=3, price=100, cost=50))
        db.flush()
        raise IntegrityError('conflict', None, RuntimeError('internal exception content'))

    monkeypatch.setattr(onec_stock, 'load', conflict)
    response = client.post(PUSH, json=payload(), headers=headers(key))
    result(response, 409, 'snapshot_conflict')
    assert 'internal exception content' not in response.text
    with Session(engine) as db:
        assert db.scalar(select(SKU.id)) is None
        assert db.scalar(select(OnecStockAttempt.code)) == 'snapshot_conflict'


def test_attempt_retention_key_check_roles_and_organization(client, engine):
    key = issue(client)
    check = SETTINGS + '/check-key'
    assert client.post(check, headers=headers(key)).json()['code'] == 'key_valid'
    assert client.post(check).json()['code'] == 'invalid_key'
    assert client.get(SETTINGS).json()['freshness']['last_request_at'] is None
    assert client.get(SETTINGS).json()['attempts'] == []
    for _ in range(54):
        assert client.post(PUSH, json=payload(dry_run=True), headers=headers(key)).status_code == 200
    assert len(client.get(SETTINGS).json()['attempts']) == 50
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert client.post(check, headers=headers(key)).status_code == 403
    read = client.get(SETTINGS).json()
    assert read['key']['prefix'] == key[:10] and key not in json.dumps(read)
    client.app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.post(check, headers=headers(key)).json()['code'] == 'invalid_key'
    foreign = client.get(SETTINGS).json()
    assert foreign['attempts'] == [] and not foreign['key_active']
    client.app.dependency_overrides[actor] = lambda: user()
    issue(client)
    assert client.post(check, headers=headers(key)).json()['code'] == 'revoked_key'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OnecStockAttempt)) == 50
        assert db.scalar(select(WarehouseStockSnapshot.id)) is None


def test_warning_in_bell_and_myday_task_from_real_worker_stage_and_recovery(client, engine, monkeypatch):
    at = now()
    key = issue(client)
    result(client.post(PUSH, json=payload(), headers=headers(key)), 200, 'received_with_warnings')
    limits = {'version': 1, 'warning_hours': 24, 'task_hours': 48, 'notification_role': 'buyer'}
    assert client.put(SETTINGS+'/freshness', json=limits).status_code == 200

    def age(hours):
        with Session(engine) as db:
            onec_stock.monitor_settings(db, 'pa1').last_received_at = at-timedelta(hours=hours)
            db.commit()

    for name in vars(cycle):
        if name.endswith('_tick') and name != 'onec_freshness_tick':
            monkeypatch.setattr(cycle, name, lambda _: {})
    age(25)
    assert cycle.run_cycle(engine)['onec_freshness']['overdue'] == 0
    with Session(engine) as db:
        assert db.scalar(select(Task.id)) is None
    client.app.dependency_overrides[actor] = lambda: user('buyer')
    notices = client.get('/notifications/inbox?category=events').json()['items']
    notice, = [notice for notice in notices if notice['kind'] == 'integration.onec_stock_stale']
    assert notice['href'] == '/supply?tab=warehouse'
    client.app.dependency_overrides[actor] = lambda: user()
    assert client.get('/v3/myday').json()['fulfillment_stock_stale'] is True
    assert all(n['id'] != notice['id'] for n in client.get('/notifications/inbox').json()['items'])
    age(49)
    assert cycle.run_cycle(engine)['onec_freshness']['overdue'] == 1
    assert cycle.run_cycle(engine)['onec_freshness']['overdue'] == 1
    with Session(engine) as db:
        task, = db.scalars(select(Task).where(Task.source == 'onec_stock_stale')).all()
        assert task.role == 'buyer' and task.status == 'open'
        worker = db.scalar(select(WorkerCycle).order_by(WorkerCycle.created_at.desc()).limit(1))
        assert worker.summary['stages']['onec_freshness']['status'] == 'succeeded'
    result(client.post(PUSH, json=payload(), headers=headers(key)), 200, 'already_received')
    assert cycle.run_cycle(engine)['onec_freshness']['overdue'] == 0
    assert client.get('/v3/myday').json()['fulfillment_stock_stale'] is False
    with Session(engine) as db:
        assert db.scalar(select(Task.status)) == 'done'
        assert db.get(Notification, notice['id']).resolved_at is not None


def test_ff23_migration_roundtrip(tmp_path):
    db = create_engine('sqlite:///' + str(tmp_path/'ff23-migration.sqlite'))
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    with db.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 't21a1b2c3d4e')
        assert not inspect(connection).has_table('onec_stock_attempts')
        command.upgrade(config, 'head')
        assert inspect(connection).get_indexes('onec_stock_attempts')[0]['name'] == 'ix_onec_attempts_scope_time'
        assert connection.scalar(text('SELECT count(*) FROM onec_stock_attempts')) == 0
        command.check(config)
        command.downgrade(config, 't21a1b2c3d4e')
        assert not inspect(connection).has_table('onec_stock_attempts')
        command.upgrade(config, 'head')
        assert inspect(connection).has_table('onec_stock_attempts')
    db.dispose()


def test_shipments_compare_manual_dispatch_with_the_current_snapshot(client, engine):
    key = issue(client)
    assert client.post(PUSH, json=payload(), headers=headers(key)).status_code == 200
    at = now()
    with Session(engine) as db:
        for identity, tenant, final, sent, accepted in [
            ('a', 'pa1', False, 14, 4), ('b', 'pa1', True, 10, 9), ('foreign', 'other', False, 100, 0),
        ]:
            db.add(ShipmentPlan(id=identity, tenant_id=tenant, sku_id='test', sku_version=1,
                version=1, channel='Ozon', account_label='Тест', origin_label='Фулфилмент',
                destination_label='Площадка', planned_on=current_day(), planned_units=sent,
                sent_units=sent, accepted_units=accepted, accepted_final=final, cancelled=False,
                source_ref='fact', source_note='Запись стенда', head_hash='fixture', created_at=at, updated_at=at))
        db.commit()
    view = client.get('/v3/supply/warehouse/movements').json()
    assert view['shipments'] == [{'channel': 'Ozon', 'shipped': 24, 'in_transit': 10, 'after_snapshot': 24}]
    client.app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert client.get('/v3/supply/warehouse/movements').status_code == 403


def test_documented_semicolon_file_accepts_quoted_cells_in_windows_1251():
    data = 'Период: 18.11.2026\nСклад фулфилмента;;12\nEXAMPLE-001;"Пример; товар";12\nИтого;;12'
    items, as_of, warnings = onec_stock.parse(onec_stock.file_rows(data.encode('cp1251'), 'example.csv'))
    assert str(as_of) == '2026-11-18' and warnings == []
    assert items[0]['name'] == 'Пример; товар' and items[0]['quantity'] == 12
