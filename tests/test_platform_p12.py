"""P12 missing UI contracts: offline, isolated SQLite, no marketplace calls."""
from datetime import date, timedelta
from hashlib import sha256
from sqlalchemy import select
from sqlalchemy.orm import Session
import pytest

from test_platform_ops import client, offline, seed as base_seed  # shared isolated service harness
from apps.api.models import Audit, OIDCSession, Task, SKU, now
from apps.api.marketplace_work_models import MarketplaceStream
from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.domains.platform_v3 import supply
from apps.api.services import platform_ops_cache


def seed(client):
    base_seed(client)
    with Session(client.app.state.engine) as db:
        sku=db.get(SKU,'sku')
        sku.status='active'
        db.commit()
    platform_ops_cache.clear()


@pytest.fixture(autouse=True)
def p12_tmp(monkeypatch, tmp_path):
    monkeypatch.setenv('TELEGRAM_REPORT_SECRET_ENV_FILE', str(tmp_path/'absent-env'))


def test_revoke_others_empty_and_unauthenticated(client):
    response=client.post('/v3/settings/sessions/revoke-others')
    assert response.status_code==200
    assert response.json()=={'revoked_count':0,'current_revoked':False,'provider_session_revoked':False}
    assert response.headers['cache-control']=='no-store'
    client.app.state.user=None
    assert client.post('/v3/settings/sessions/revoke-others').status_code==401


@pytest.mark.parametrize('role',['head','designer','marketplace_manager'])
def test_revoke_others_preserves_current_and_other_subject_and_tenant(client,role):
    client.app.state.user['roles']=[role]
    with Session(client.app.state.engine) as db:
        for key,subject,tenant in [('current','owner','test'),('other','owner','test'),('someone','someone','test'),('tenant','owner','other')]:
            db.add(OIDCSession(token_hash=sha256(key.encode()).hexdigest(),subject=subject,tenant_id=tenant,roles=[role],expires_at=now()+timedelta(days=1)))
        db.commit()
    client.cookies.set('slim_session','current')
    response=client.post('/v3/settings/sessions/revoke-others')
    assert response.status_code==200,response.text
    assert response.json()['revoked_count']==1
    assert not response.json()['current_revoked']
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(OIDCSession))))==3
        event=db.scalar(select(Audit).where(Audit.action=='session.own_revoked'))
        assert event.detail['include_current'] is False
        assert 'other' not in str(event.detail)


def test_integrations_allowlist_hides_secrets_and_private_financial_documents(client,monkeypatch):
    seed(client)
    monkeypatch.setenv('WB_API_TOKEN','TOKEN-DO-NOT-EXPOSE')
    with Session(client.app.state.engine) as db:
        db.add(MarketplaceStream(tenant_id='test',account_id='wb',kind='stocks',enabled=True,interval_minutes=60,
            error='401 Bearer TOKEN-DO-NOT-EXPOSE'))
        for identity,tenant,private in [('public','test',False),('private','test',True),('foreign','other',False)]:
            db.add(FinancialLinkedSource(tenant_id=tenant,document_id=identity,url='https://secret.example/'+identity,
                name='PRIVATE-NAME-'+identity,owner_subject='owner',owner_roles=['head'],configuration={'private':private}))
        db.commit()
    data=client.get('/v3/settings/integrations')
    assert data.status_code==200,data.text
    assert data.json()['tokens']['wb']=='задан'
    assert len([r for r in data.json()['sources'] if r['provider']=='google_sheets'])==1
    assert data.json()['streams'][0]['error']=='Ошибка синхронизации; проверьте доступ источника'
    for secret in ('TOKEN-DO-NOT-EXPOSE','PRIVATE-NAME','secret.example','Bearer'):
        assert secret not in data.text
    client.app.state.user['roles']=['designer']
    data=client.get('/v3/settings/integrations').json()
    assert next(r for r in data['sources'] if r['provider']=='google_sheets')['state']=='no_data'


def test_replenishment_enrichment_keeps_legacy_quantities(client):
    seed(client)
    data=client.get('/v3/supply/replenishment').json()['data']
    assert 'sources' in data
    assert all('channels' in row for row in data['items'])
    with Session(client.app.state.engine) as db:
        old=supply.recommendations(client.app.state.user,db)
        assert [(i['id'],i['quantity'],i['days_stock'],i['reason']) for i in data['items']]==[(i['id'],i['quantity'],i['days_stock'],i['reason']) for i in old['items']]


@pytest.fixture
def task_client(client):
    # Only P12 adds this writer to the shared read contract harness.
    return client


def test_supply_task_empty_invalid_permissions_and_atomic_audit(task_client):
    client=task_client
    body={'sku_ids':['sku'],'role':'buyer','due_on':str(date.today()+timedelta(days=1))}
    assert client.post('/v3/supply/task',json=body).status_code==404
    seed(client)
    response=client.post('/v3/supply/task',json=body)
    assert response.status_code==201,response.text
    task=response.json()
    assert task['product']['id']=='sku'
    assert 'PA2-1' in task['comments'][0]['text']
    assert 'количество: нет данных' in task['comments'][0]['text']
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(Task))))==1
        events=list(db.scalars(select(Audit).where(Audit.action.in_(('task.created','task.comment_added')))))
        assert len(events)==2
        assert {event.detail['id'] for event in events}=={task['id']}
    # One missing line means no task or audit is written.
    assert client.post('/v3/supply/task',json={**body,'sku_ids':['sku','foreign']}).status_code==404
    for role in ('designer','marketplace_manager','viewer'):
        client.app.state.user['roles']=[role]
        assert client.post('/v3/supply/task',json=body).status_code==403
    with Session(client.app.state.engine) as db:
        assert len(list(db.scalars(select(Task))))==1
    client.app.state.user=None
    assert client.post('/v3/supply/task',json=body).status_code==401


def test_supply_task_rejects_bad_selection_or_deadline_without_writing(client):
    seed(client)
    body={'sku_ids':['sku'],'role':'buyer','due_on':str(date.today()-timedelta(days=2))}
    assert client.post('/v3/supply/task',json=body).status_code==422
    assert client.post('/v3/supply/task',json={**body,'sku_ids':[]}).status_code==422
    assert client.post('/v3/supply/task',json={**body,'sku_ids':['sku']*51}).status_code==422
    with Session(client.app.state.engine) as db:
        assert not list(db.scalars(select(Task)))


def test_automation_only_reads_rules(client):
    result=client.get('/v3/settings/automation')
    assert result.status_code==200
    assert result.json()['read_only']
    assert result.json()['rules']
    assert not result.json()['flags']['AUTOPILOT_LIVE_WRITES']
    assert client.put('/v3/settings/automation',json={'flags':{'AUTOPILOT_LIVE_WRITES':True}}).status_code==405


@pytest.mark.parametrize('role',['marketplace_manager','designer'])
def test_supply_section_exposes_permitted_stock_without_procurement(client,role):
    from apps.api.services import platform
    client.app.state.user['roles']=[role]
    with Session(client.app.state.engine) as db:
        assert 'supply' in platform.me(db,client.app.state.user)['sections']
    assert client.get('/v3/supply/stock').status_code==200
    assert client.get('/v3/supply/replenishment').status_code==403
