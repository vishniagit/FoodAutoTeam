from datetime import date, timedelta
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceStream
from apps.api.models import Audit, Base, Notification, now
from apps.api.queue_models import QueueDelivery
from apps.api.security import actor, db_session
from apps.api.services import notification_inbox, system_health as health
from apps.api.warehouse_stock_models import WarehouseStockSnapshot
from apps.api.workspace_models import OutboxEvent

TENANT = 'health-fixture'


@pytest.fixture
def engine():
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def user(role, tenant=TENANT):
    return {'id': f'fixture:{role}', 'tenant_id': tenant, 'roles': [role]}


def test_local_and_offsite_receipts(tmp_path, monkeypatch):
    at = now()
    archive = tmp_path/'valid.dump'
    archive.write_bytes(b'dump')
    manifest = archive.with_suffix('.dump.json')
    manifest.write_text(json.dumps({'bytes': 4, 'archive_readable': True,
                                    'created_at': (at - timedelta(hours=31)).isoformat()}))
    (tmp_path/'partial.dump.json').write_text('{"archive_readable": true')
    assert health.fresh(health.latest_local_backup(tmp_path), at, 30, 'Локальный').status == 'warning'
    monkeypatch.setattr(health, 'receipts', lambda *args: iter([(at - timedelta(hours=2), {'verified': True})]))
    assert health.fresh(health.latest_offsite(at), at, 30, 'Внешний').status == 'ok'
    archive.write_bytes(b'different')
    assert health.latest_local_backup(tmp_path) is None


@pytest.mark.parametrize(('percent', 'status'), [(85, 'ok'), (85.01, 'warning'), (92, 'warning'), (92.01, 'critical')])
def test_disk_threshold(percent, status):
    assert health.disk(percent, 85, 92).status == status


def test_onec_considers_business_date_even_if_loaded_recently(engine):
    at = now()
    with Session(engine) as db:
        assert health.onec(db, TENANT, at, 36).status == 'unknown'
        snapshot = WarehouseStockSnapshot(tenant_id=TENANT, as_of=date(2026, 10, 1), source='integration',
                                          payload_hash='fake', row_count=1, total=1, author='fixture', created_at=at)
        db.add(snapshot)
        assert health.onec(db, TENANT, at, 36).status == 'warning'
        snapshot.as_of = at.astimezone(health.onec_stock.MSK).date()
        assert health.onec(db, TENANT, at, 36).status == 'ok'


def test_marketplace_failure_duration_and_pause(engine):
    at = now()
    with Session(engine) as db:
        account = MarketplaceAccount(tenant_id=TENANT, provider='wb', account_key='fixture', label='fixture',
                                     secret_ref='private')
        db.add(account)
        db.flush()
        stream = MarketplaceStream(tenant_id=TENANT, account_id=account.id, kind='sales', enabled=True,
                                   interval_minutes=60, error='do not include in response',
                                   error_since=at - timedelta(hours=24))
        db.add(stream)
        assert health.marketplaces(db, TENANT, at, 24).status == 'ok'
        stream.error_since -= timedelta(minutes=1)
        result = health.marketplaces(db, TENANT, at, 24)
        assert result.status == 'warning'
        assert 'WB' in result.detail and 'do not include' not in result.detail
        stream.enabled = False
        assert health.marketplaces(db, TENANT, at, 24).status == 'unknown'



def test_finance_sources_observation():
    assert health.finance_sources(None, 24).status == 'unknown'
    assert health.finance_sources([], 24).status == 'ok'
    result = health.finance_sources(['ЮНИТ', 'Без загрузок'], 24)
    assert result.status == 'warning' and result.detail == 'Не загружаются дольше 24 ч: «Без загрузок», «ЮНИТ».'


def test_injected_finance_probe_and_alert_copy(engine, monkeypatch):
    at = now()-timedelta(days=4)
    monkeypatch.setattr(health, 'host_inputs', lambda at: (Path('.'), at, at, 50, True))
    calls, sent = [], []
    def probe(db, tenant, since):
        calls.append((tenant, since))
        return ['ЮНИТ']
    def notify(tenant, text):
        sent.append((tenant, text))
        return 1
    assert health.tick(engine, at, [TENANT])['notified'] == 0
    with Session(engine) as db:
        # Without a probe the check is not stored at all, never a false «ok».
        assert health.view(db, TENANT).checks[-1].code == 'finance_sources'
        assert health.view(db, TENANT).checks[-1].status == 'unknown'
    result = health.tick(engine, at+timedelta(minutes=10), [TENANT], finance_probe=probe, notify=notify)
    assert calls == [(TENANT, at+timedelta(minutes=10)-timedelta(hours=24))]
    assert result['notified'] == 1
    (tenant, text), = sent
    assert tenant == TENANT and '⚠️ Финансовые файлы: Не загружаются дольше 24 ч: «ЮНИТ».' in text.splitlines()
    assert text.endswith('/settings?tab=system')
    # The same episode is copied again only after a day, like the inbox notice.
    assert health.tick(engine, at+timedelta(minutes=20), [TENANT], finance_probe=probe, notify=notify)['notified'] == 0
    assert health.tick(engine, at+timedelta(days=1, minutes=10), [TENANT], finance_probe=probe, notify=notify)['notified'] == 1
    health.tick(engine, at+timedelta(days=1, minutes=20), [TENANT], finance_probe=lambda *args: [], notify=notify)
    assert '✅ Финансовые файлы: восстановилось' in sent[-1][1].splitlines()

def test_nightly_reads_last_actual_run(tmp_path):
    at = now()
    report = tmp_path/'latest.json'
    assert health.nightly(report, at, 36).status == 'warning'
    report.write_text('not json')
    assert health.nightly(report, at, 36).status == 'unknown'
    for hours, status, expected in [(35, 'ok', 'ok'), (37, 'ok', 'warning'), (1, 'failed', 'warning')]:
        report.write_text(json.dumps({'status': 'skipped', 'at': at.isoformat(),
                                      'last_run': {'status': status, 'at': (at-timedelta(hours=hours)).isoformat()}}))
        assert health.nightly(report, at, 36).status == expected


def test_queue_ignores_future_retry_and_reports_stuck(engine):
    at = now()
    with Session(engine) as db:
        event = OutboxEvent(tenant_id=TENANT, event_type='fixture', payload={}, created_at=at-timedelta(hours=2))
        db.add(event)
        db.flush()
        assert health.queue(db, TENANT, at, 30, True).status == 'critical'
        retry = QueueDelivery(tenant_id=TENANT, event_id=event.id, state='retry', next_attempt_at=at+timedelta(hours=1))
        db.add(retry)
        assert health.queue(db, TENANT, at, 30, True).status == 'ok'
        assert health.queue(db, TENANT, at, 30, None).status == 'unknown'
        assert health.queue(db, TENANT, at, 30, False).status == 'critical'


def test_tick_cadence_episodes_and_audit(engine, monkeypatch):
    at = now()-timedelta(days=4)
    monkeypatch.setattr(health, 'host_inputs', lambda at: (Path('.'), at, at, 93, True))
    states = {'disk': health.Observation('warning', 'fixture')}
    monkeypatch.setattr(health, 'observations', lambda *args: states)
    assert health.tick(engine, at, [TENANT])['checked'] == 1
    assert health.tick(engine, at+timedelta(minutes=9), [TENANT])['checked'] == 0

    def notices():
        with Session(engine) as db:
            return {n.object_ref: n for n in db.scalars(select(Notification))}

    assert notices()['disk'].event_count == 1
    states['disk'] = health.Observation('critical', 'fixture')
    health.tick(engine, at+timedelta(hours=23), [TENANT])
    assert notices()['disk'].event_count == 1
    health.tick(engine, at+timedelta(days=1), [TENANT])
    assert notices()['disk'].event_count == 2
    states['disk'] = health.Observation('unknown', 'fixture')
    health.tick(engine, at+timedelta(days=1, minutes=10), [TENANT])
    assert set(notices()) == {'disk'}
    states['disk'] = health.Observation('ok', 'fixture')
    for minute in (20, 30):
        health.tick(engine, at+timedelta(days=1, minutes=minute), [TENANT])
    assert notices()['disk'].resolved_at
    assert notices()['disk:recovered'].event_count == 1

    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'system.health_updated'))
        assert notification_inbox.summary(db, user('admin'))['unread_count'] == 1
        assert notification_inbox.summary(db, user('head'))['unread_count'] == 1
        assert notification_inbox.summary(db, user('marketplace_manager'))['unread_count'] == 0
        assert notification_inbox.summary(db, user('head', 'different-tenant'))['unread_count'] == 0
        item, = notification_inbox.listing(db, user('head'))['items']
        assert item['href'] == health.SYSTEM_LINK


def test_screen_permissions_empty_and_populated(engine, monkeypatch):
    role = 'head'

    def session():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, actor, lambda: user(role))
    monkeypatch.setitem(app.dependency_overrides, db_session, session)
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    with TestClient(app) as client:
        response = client.get('/v3/settings/system-health')
        assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
        assert set(r['status'] for r in response.json()['checks']) == {'unknown'}
        with Session(engine) as db:
            health.update(db, TENANT, {'disk': health.Observation('warning', 'Осталось мало места')}, {}, now())
            db.commit()
        role = 'marketplace_manager'
        response = client.get('/v3/settings/system-health')
        disk = next(c for c in response.json()['checks'] if c['code'] == 'disk')
        assert disk['status'] == 'warning' and disk['since'] and disk['checked_at']
        role = 'designer'
        assert client.get('/v3/settings/system-health').status_code == 403


def test_worker_injects_finance_probe_and_alert_into_health(monkeypatch):
    from apps.worker import cycle
    seen = {}
    monkeypatch.setattr(cycle, 'system_health_tick', lambda engine, **kwargs: seen.update(kwargs) or {'status': 'complete'})
    assert cycle.system_health_stage(None) == {'status': 'complete'}
    assert {key: (f.__module__, f.__name__) for key, f in seen.items()} == {
        'finance_probe': ('apps.api.services.finance_sources', 'failing_sources'),
        'notify': ('apps.api.services.telegram_report_delivery', 'system_alert')}
