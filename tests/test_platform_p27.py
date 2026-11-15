"""P27: offline receiver lifecycle, ACL, freshness and key confidentiality."""
import importlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from apps.api.models import Audit, SKU, Task, now
from apps.api.security import actor, PERMISSIONS
from apps.api.services import onec_stock
from apps.api.warehouse_stock_models import IntegrationKey, OnecStockSettings, WarehouseStockSnapshot, WarehouseStockRow
from test_platform_api_core import client, engine, offline, user  # noqa: F401
from test_replenishment_pipeline import source
from apps.api.services.replenishment import project


def role(client, value='head', tenant='pa1'):
    client.app.dependency_overrides[actor] = lambda: user(value, tenant)


@pytest.mark.parametrize('value', ['head', 'admin', 'buyer', 'marketplace_manager', 'designer', 'viewer'])
def test_settings_rights_and_empty_data(client, value):
    role(client, value)
    response = client.get('/v3/settings/onec-stock')
    assert response.status_code == (200 if 'integrations.read' in PERMISSIONS[value] else 403)
    if response.status_code == 200:
        data = response.json()
        assert data['key'] is None and data['snapshot'] is None and data['history'] == []
        assert data['matched'] is None and data['unmatched'] is None and data['rows'] is None
        assert data['warehouse_freshness']['stock_fresh'] is None
        assert response.headers['cache-control'] == 'no-store'
    allowed = 'integrations.write' in PERMISSIONS[value]
    assert client.post('/v3/settings/onec-stock/key').status_code == (200 if allowed else 403)
    assert client.put('/v3/settings/onec-stock/freshness', json={'version': 0, 'warning_hours': 12, 'task_hours': 24}).status_code == (200 if allowed else 403)
    assert client.delete('/v3/settings/onec-stock/key').status_code == (200 if allowed else 403)


def test_anonymous_denied(client):
    def missing(): raise HTTPException(401, 'Вход необходим')
    client.app.dependency_overrides[actor] = missing
    assert client.get('/v3/settings/onec-stock').status_code == 401
    assert client.post('/v3/settings/onec-stock/key').status_code == 401
    assert client.delete('/v3/settings/onec-stock/key').status_code == 401
    assert client.put('/v3/settings/onec-stock/freshness', json={'version': 0}).status_code == 401
    assert client.post('/v3/supply/warehouse/matching-task', json={'code': 'unknown'}).status_code == 401


def product(engine):
    with Session(engine) as db:
        for tenant, identity in [('pa1', 'sku'), ('other', 'foreign')]:
            db.add(SKU(id=identity, tenant_id=tenant, code='P27-001', name='Тестовый склад', category='Еда', cost=1, price=2, stock=3))
        db.commit()


def upload(client, key, **extra):
    return client.post('/integrations/onec/stock', headers={'X-Integration-Key': key}, json={
        'as_of': now().date().isoformat(), 'rows': [{'code': 'P27-001', 'quantity': 12}, {'code': 'P27-UNKNOWN', 'quantity': 7}], **extra})


def test_receiver_lifecycle_tenant_replay_history_and_secrets(client, engine, caplog):
    product(engine)
    first = client.post('/v3/settings/onec-stock/key')
    assert first.headers['cache-control'] == 'no-store'
    key = first.json()['key']
    assert upload(client, key, dry_run=True).json()['dry_run']
    assert client.get('/v3/settings/onec-stock').json()['last_load'] is None
    assert upload(client, key).status_code == 200
    assert upload(client, key).json()['unchanged'] is True
    data = client.get('/v3/settings/onec-stock').json()
    assert data['matched'] == 1 and data['unmatched'] == 1 and data['rows'] == 2
    assert len(data['history']) == 1 and data['history'][0]['source'] == 'integration'
    assert data['freshness']['receipt_recorded'] is True
    with Session(engine) as db:
        assert db.get(SKU, 'sku').stock == 12 and db.get(SKU, 'foreign').stock == 3
        all_data = [r.detail for r in db.scalars(select(Audit))]
        all_data += [r.summary for r in db.scalars(select(WarehouseStockSnapshot))]
        all_data += [r.key_hash for r in db.scalars(select(IntegrationKey))]
        all_data += [r.name for r in db.scalars(select(WarehouseStockRow))]
        assert key not in json.dumps(all_data, default=str)
    for path in ['/v3/settings/onec-stock', '/settings/onec-stock', '/v3/supply/warehouse', '/v3/supply/replenishment', '/v3/settings/audit']:
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert key not in response.text
    role(client, tenant='other')
    assert client.get('/v3/settings/onec-stock').json()['history'] == []
    assert client.get('/v3/supply/warehouse').json()['data']['snapshot'] is None
    role(client)
    rotated = client.post('/v3/settings/onec-stock/key').json()['key']
    assert upload(client, key).status_code == 401
    assert upload(client, rotated).status_code == 200
    assert client.delete('/v3/settings/onec-stock/key').status_code == 200
    assert upload(client, rotated).status_code == 401
    assert client.delete('/v3/settings/onec-stock/key').status_code == 404
    too_long = key * 10
    response = upload(client, too_long)
    assert response.status_code == 401 and key not in response.text
    assert key not in caplog.text and rotated not in caplog.text


def test_freshness_limits_role_cas_and_recovery(client, engine):
    settings = {'version': 0, 'warning_hours': 1, 'task_hours': 2, 'notification_role': 'head'}
    assert client.put('/v3/settings/onec-stock/freshness', json={**settings, 'notification_role': 'designer'}).status_code == 422
    assert client.put('/v3/settings/onec-stock/freshness', json={**settings, 'task_hours': 1}).status_code == 422
    response = client.put('/v3/settings/onec-stock/freshness', json=settings)
    assert response.status_code == 200 and response.json()['notification_role'] == 'head'
    assert client.put('/v3/settings/onec-stock/freshness', json=settings).status_code == 409
    product(engine)
    key = client.post('/v3/settings/onec-stock/key').json()['key']
    assert upload(client, key, as_of=(now().date()-timedelta(days=3)).isoformat()).status_code == 200
    onec_stock.freshness_tick(engine)
    onec_stock.freshness_tick(engine)
    with Session(engine) as db:
        tasks = list(db.scalars(select(Task).where(Task.source == 'onec_stock_stale')))
        assert len(tasks) == 1 and tasks[0].role == 'head'
    assert client.put('/v3/settings/onec-stock/freshness', json={**settings, 'version': 1, 'notification_role': 'admin'}).status_code == 200
    with Session(engine) as db:
        assert db.scalar(select(Task).where(Task.source == 'onec_stock_stale')).role == 'admin'
    assert upload(client, key).status_code == 200
    # Pick a threshold that keeps today's midnight business date fresh.
    assert client.put('/v3/settings/onec-stock/freshness', json={**settings, 'version': 2, 'warning_hours': 24, 'task_hours': 48}).status_code == 200
    onec_stock.freshness_tick(engine)
    with Session(engine) as db:
        assert db.scalar(select(Task).where(Task.source == 'onec_stock_stale')).status == 'done'


def test_file_freshness_checks_business_date_receipt_and_zero_stock(engine):
    product(engine)
    at = datetime(2026, 11, 15, 12, tzinfo=timezone.utc)
    with Session(engine) as db:
        onec_stock.load(db, user(), [{'warehouse': 'Склад', 'code': 'P27-001', 'name': '', 'quantity': 0}], at.date(), source='file', dry_run=False)
        snapshot = onec_stock.latest(db, 'pa1')
        snapshot.created_at = at
        db.commit()
        fresh = onec_stock.warehouse_freshness(db, 'pa1', at)
        warning = onec_stock.warehouse_freshness(db, 'pa1', at+timedelta(hours=25))
        stale = onec_stock.warehouse_freshness(db, 'pa1', at+timedelta(hours=49))
        assert fresh['stock_fresh'] is True and fresh['source'] == 'file'
        # F1: business age starts at Moscow end of day; only overdue blocks.
        assert warning['status'] == 'warning' and warning['stock_fresh'] is True
        assert stale['stock_fresh'] is False
        # Replaying old business data with a fresh receive timestamp stays stale.
        snapshot.created_at = at+timedelta(days=3)
        db.commit()
        assert onec_stock.warehouse_freshness(db, 'pa1', at+timedelta(days=3))['stock_fresh'] is False
    line, item, evidence = source()
    evidence['own'].update(physical=0, available=0, free=0)
    evidence['warehouse_freshness'] = stale
    result = project(line, item, evidence)
    assert result['stock_fresh'] is False and result['quantity'] is None and result['enough'] is False
    assert result['estimate_quantity'] > 0 and result['pipeline']['own_used'] == 0


def test_freshness_blocks_replenishment_and_invalidates_cache_at_boundary(client, engine, monkeypatch):
    product(engine)
    at = datetime(2026, 11, 15, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(onec_stock, 'now', lambda: at)
    key = client.post('/v3/settings/onec-stock/key').json()['key']
    assert upload(client, key, as_of=at.date().isoformat()).status_code == 200
    with Session(engine) as db:
        onec_stock.latest(db, 'pa1').created_at = at
        db.commit()
    assert client.get('/v3/supply/replenishment').json()['data']['warehouse_freshness']['stock_fresh'] is True
    monkeypatch.setattr(onec_stock, 'now', lambda: at+timedelta(days=3))
    data = client.get('/v3/supply/replenishment').json()['data']
    assert data['warehouse_freshness']['stock_fresh'] is False
    assert all(row['stock_fresh'] is False and row['quantity'] is None for row in data['items'])


def test_matching_task_missing_matched_duplicate_permissions_and_tenant(client, engine):
    assert client.post('/v3/supply/warehouse/matching-task', json={'code': 'P27-UNKNOWN'}).status_code == 404
    product(engine)
    key = client.post('/v3/settings/onec-stock/key').json()['key']
    assert upload(client, key).status_code == 200
    assert client.post('/v3/supply/warehouse/matching-task', json={'code': 'P27-001'}).status_code == 409
    response = client.post('/v3/supply/warehouse/matching-task', json={'code': 'P27-UNKNOWN'})
    assert response.status_code == 200, response.text
    assert response.json()['object_ref'] == 'onec:P27-UNKNOWN'
    assert client.post('/v3/supply/warehouse/matching-task', json={'code': 'P27-UNKNOWN'}).json()['id'] == response.json()['id']
    role(client, tenant='other')
    assert client.post('/v3/supply/warehouse/matching-task', json={'code': 'P27-UNKNOWN'}).status_code == 404
    role(client, value='viewer')
    assert client.post('/v3/supply/warehouse/matching-task', json={'code': 'P27-UNKNOWN'}).status_code == 403
    with Session(engine) as db:
        assert list(db.scalars(select(Audit.action).where(Audit.action == 'warehouse.matching_requested'))) == ['warehouse.matching_requested']


def test_notification_role_migration_roundtrip_preserves_existing_settings(engine):
    migration = importlib.import_module('apps.api.migrations.versions.p27a1b2c3d4e_onec_notification_role')
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
            connection.execute(text("INSERT INTO onec_stock_settings (id, tenant_id, created_at, updated_at, warning_hours, task_hours, version) VALUES ('old', 'pa1', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 12, 36, 4)"))
            migration.upgrade()
            assert connection.execute(text("SELECT notification_role, warning_hours, version FROM onec_stock_settings")).one() == ('buyer', 12, 4)
            migration.downgrade()
            assert 'notification_role' not in {c['name'] for c in inspect(connection).get_columns('onec_stock_settings')}
            migration.upgrade()
            assert connection.scalar(text("SELECT version FROM onec_stock_settings")) == 4
