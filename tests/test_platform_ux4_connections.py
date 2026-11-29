from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api import security
from apps.api.domains.platform_v3 import settings, tasks
from apps.api.main import app as _metadata
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceStream
from apps.api.models import Audit, Base, Notification, Task
from apps.api.services import integration_requests, marketplace_work
from apps.api.workspace_models import Employee

ROOT = '/v3/settings/integrations'


@pytest.fixture
def stand(monkeypatch):
    db_engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(db_engine)
    app = FastAPI()
    app.state.engine = db_engine
    actor = {'id': 'manager', 'tenant_id': 'ux4', 'roles': ['marketplace_manager']}
    app.dependency_overrides[security.actor] = lambda: actor
    app.include_router(settings.router, prefix='/v3')
    app.include_router(tasks.router, prefix='/v3')
    monkeypatch.setattr(marketplace_work, 'account_key', lambda provider: 'key')
    monkeypatch.setattr(marketplace_work, 'stream_configured', lambda provider, kind: kind == 'sales')
    with Session(db_engine) as db:
        for tenant, suffix in [('ux4', ''), ('other', '-other')]:
            db.add(MarketplaceAccount(tenant_id=tenant, id='account'+suffix, provider='ozon',
                                      label='Учебный кабинет', account_key='key', secret_ref='fixture'))
            db.add(MarketplaceStream(tenant_id=tenant, id='ads'+suffix, account_id='account'+suffix,
                                     kind='ozon_ads_daily', interval_minutes=120))
        db.add(MarketplaceStream(tenant_id='ux4', id='sales', account_id='account', kind='sales', interval_minutes=120))
        db.add_all([Employee(tenant_id='ux4', id=slug, name=slug.title(), roles=[role], subject=slug)
                    for slug, role in [('head', 'head'), ('admin', 'admin'), ('manager', 'marketplace_manager')]])
        db.commit()
    with TestClient(app) as client:
        yield client, actor, db_engine
    db_engine.dispose()


def test_connection_owner_and_daily_request(stand, monkeypatch):
    client, actor, db_engine = stand
    at = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(integration_requests, 'now', lambda: at)
    view = client.get(ROOT).json()
    assert view['connection_owner']['employee'] == {'id': 'head', 'name': 'Head'}
    assert view['connection_owner']['options'] == []
    assert client.put(ROOT+'/owner', json={'version': 0, 'employee_id': 'admin'}).status_code == 403
    actor['roles'] = ['head']
    assert client.put(ROOT+'/owner', json={'version': 0, 'employee_id': 'missing'}).status_code == 404
    owner = client.put(ROOT+'/owner', json={'version': 0, 'employee_id': 'admin'}).json()
    assert owner['employee']['id'] == 'admin' and owner['version'] == 1
    assert client.put(ROOT+'/owner', json={'version': 0, 'employee_id': 'head'}).status_code == 409
    actor['roles'] = ['viewer']
    assert client.post(ROOT+'/streams/ads/request').status_code == 403
    actor['roles'] = ['marketplace_manager']
    assert client.post(ROOT+'/streams/ads-other/request').status_code == 404
    assert client.post(ROOT+'/streams/sales/request').status_code == 409
    first = client.post(ROOT+'/streams/ads/request').json()
    repeat = client.post(ROOT+'/streams/ads/request').json()
    assert first['created'] and repeat == {**first, 'created': False}
    response = client.get('/v3/tasks/'+first['task_id'])
    assert response.status_code == 200, response.text
    task = response.json()
    assert 'Нужен ключ API' in task['description']
    assert '/settings?tab=integrations&stream=ads' in response.text
    with Session(db_engine) as db:
        assert db.get(Task, first['task_id']).assignee_id == 'admin'
        assert len(list(db.scalars(select(Task)))) == 1
        assert db.scalar(select(Notification).where(Notification.object_ref == first['task_id'])).subject == 'admin'
        assert db.scalar(select(Audit).where(Audit.action == 'integration.connection_requested')).detail['need'] == 'key'
    at += timedelta(hours=24)
    later = client.post(ROOT+'/streams/ads/request').json()
    assert later['created'] and later['task_id'] != first['task_id']


def test_owner_falls_back_and_empty_tenant_is_safe(stand):
    client, actor, db_engine = stand
    with Session(db_engine) as db:
        db.get(Employee, 'head').active = False
        db.commit()
    assert client.get(ROOT).json()['connection_owner']['employee']['id'] == 'admin'
    actor['tenant_id'] = 'other'
    assert client.get(ROOT).json()['connection_owner']['employee'] is None
    assert client.post(ROOT+'/streams/ads-other/request').status_code == 409
