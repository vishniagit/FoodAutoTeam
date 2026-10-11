from uuid import uuid4
import hashlib
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, DemoSession, SKU, now
from apps.api.security import actor, PERMISSIONS, ROLES

ORIGIN = {'Origin': 'http://127.0.0.1:3000'}

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('DEMO_MODE', 'true')
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + str(tmp_path / 'test.db'))
    with TestClient(app, headers=ORIGIN) as c:
        yield c
    app.dependency_overrides.clear()

def login(client, role='head'):
    assert client.post('/auth/demo', json={'role': role}).status_code == 200

def test_no_anonymous_access(client):
    assert client.get('/tasks').status_code == 401
    assert client.patch('/catalog/anything/stock', json={'stock': 1}).status_code == 401

@pytest.mark.parametrize('role', ROLES)
def test_role_finance_permissions(client, role):
    login(client, role)
    assert client.get('/finance').status_code == (200 if 'finance.read' in PERMISSIONS[role] else 403)
    assert client.get('/audit').status_code == (200 if 'audit.read' in PERMISSIONS[role] else 403)

def test_workflow_and_stale_version(client):
    login(client)
    t = client.post('/tasks', json={'title': 'Проверить новую поставку', 'role': 'buyer'}).json()
    assert client.patch('/tasks/'+t['id'], json={'status':'done','version':1}).status_code == 422
    assert client.patch('/tasks/'+t['id'], json={'status':'in_progress','version':1}).status_code == 200
    assert client.patch('/tasks/'+t['id'], json={'status':'waiting','version':1}).status_code == 409
    assert client.patch('/tasks/'+t['id'], json={'status':'waiting','version':2}).status_code == 200
    assert client.patch('/tasks/'+t['id'], json={'status':'done','version':3}).status_code == 200
    assert any(a['action']=='task.status_changed' for a in client.get('/audit').json())

def test_approval_requires_head(client):
    login(client,'designer')
    task = next(t for t in client.get('/tasks').json() if t['status']=='waiting')
    assert client.patch('/tasks/'+task['id'], json={'status':'done','version':1}).status_code == 403
    login(client)
    assert client.patch('/tasks/'+task['id'], json={'status':'done','version':1}).status_code == 200

def test_visibility_and_assignment(client):
    login(client,'buyer')
    assert all(t['role']=='buyer' for t in client.get('/tasks').json())
    assert client.post('/tasks',json={'title':'Чужая задача','role':'finance'}).status_code == 403
    assert client.post('/tasks',json={'title':'   ','role':'buyer'}).status_code == 422

def test_automation_idempotence_and_resolution(client):
    login(client)
    assert client.post('/automation/run').json()['created'] == 3
    for _ in range(10):
        assert client.post('/automation/run').json()['created'] == 0
    sku = next(s for s in client.get('/catalog').json() if s['code']=='ST-001')
    assert client.patch('/catalog/'+sku['id']+'/stock',json={'stock':200}).status_code == 200
    assert client.post('/automation/run').json()['closed'] == 1
    assert client.post('/automation/run').json()['closed'] == 0
    assert client.post('/automation/run').json()['external_writes'] == 0

def test_disabled_rule_and_invalid_threshold(client):
    login(client)
    r=client.get('/automation').json()[0]
    assert client.put('/automation/'+r['id'],json={'version':1,'enabled':True,'threshold':0,'schedule_minutes':0,'source_note':'Invalid threshold check','idempotency_key':str(uuid4())}).status_code == 422
    assert client.put('/automation/'+r['id'],json={'version':1,'enabled':False,'threshold':100,'schedule_minutes':0,'source_note':'Disable internal rule','idempotency_key':str(uuid4())}).status_code == 200
    assert client.post('/automation/run').json()['created'] == 0

def test_tenant_isolation(client):
    login(client)
    sku=client.get('/catalog').json()[0]
    task=client.get('/tasks').json()[0]
    app.dependency_overrides[actor] = lambda: {'id':'other-user','roles':['head'],'tenant_id':'other','demo':False}
    assert client.get('/catalog').json() == []
    assert client.get('/tasks').json() == []
    assert client.get('/audit').json() == []
    assert client.patch('/catalog/'+sku['id']+'/stock',json={'stock':0}).status_code == 404
    assert client.patch('/tasks/'+task['id'],json={'status':'done','version':1}).status_code == 404

def test_audit_immutable(client):
    login(client)
    client.post('/automation/run')
    with app.state.engine.begin() as conn:
        with pytest.raises(Exception, match='append-only'):
            conn.execute(text("UPDATE audit SET actor = 'fake'"))
        with pytest.raises(Exception, match='append-only'):
            conn.execute(text('DELETE FROM audit'))

def test_csrf_logout_expiration_and_rotation(client):
    login(client)
    token=client.cookies.get('slim_session')
    assert client.post('/automation/run',headers={'Origin':'https://evil.example'}).status_code == 403
    assert client.post('/auth/demo',json={'role':'admin'},headers={'Origin':'https://evil.example'}).status_code == 403
    login(client,'buyer')
    with Session(app.state.engine) as db:
        assert db.get(DemoSession,hashlib.sha256(token.encode()).hexdigest()) is None
        session=db.get(DemoSession,hashlib.sha256(client.cookies.get('slim_session').encode()).hexdigest())
        session.expires_at=now()-timedelta(seconds=1)
        db.commit()
    assert client.get('/tasks').status_code == 401
    login(client)
    assert client.post('/auth/logout').status_code == 200
    assert client.get('/tasks').status_code == 401

def test_demo_disabled_and_bearer_fail_closed(client, monkeypatch):
    login(client)
    monkeypatch.setenv('DEMO_MODE','false')
    assert client.post('/auth/demo',json={'role':'head'}).status_code == 404
    assert client.get('/tasks').status_code == 401
    assert client.get('/tasks',headers={'Authorization':'Bearer fake'}).status_code == 503

def test_negative_stock_and_exact_money(client):
    login(client)
    sku=client.get('/catalog').json()[0]
    assert client.patch('/catalog/'+sku['id']+'/stock',json={'stock':-1}).status_code == 422
    row=client.get('/finance').json()[0]
    assert row['price']=='490.00' and row['cost']=='215.00' and row['gross_margin']=='56.1'
