from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.models import Base, SKU, Rule, Task, Notification, now
from apps.api.workspace_models import OutboxEvent, IntegrationAccount
from apps.api.queue_models import QueueDelivery
from apps.api.services import automation, event_worker
from apps.api.services.queue_health import health
from apps.worker import cycle


@pytest.fixture
def worker_engine():
    engine=create_engine('sqlite://',poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='one',code='sku',name='Product',category='Food',stock=0,price=100,cost=50,status='active'))
        db.add(Rule(id='rule',tenant_id='one',kind='stock_low',threshold=10,schedule_minutes=15,next_run_at=now()-timedelta(minutes=1)))
        db.add(IntegrationAccount(id='account',tenant_id='one',system='wb',name='Account',secret_ref='vault://private',expires_at=now()+timedelta(days=1)))
        db.add(OutboxEvent(id='event',tenant_id='one',event_type='sku.created',payload={'sku_id':'sku'}))
        db.commit()
    yield engine
    engine.dispose()


def sources(db):
    return {row.source for row in db.scalars(select(Task))}


def test_daily_anomalies_wait_for_successful_sync(worker_engine, monkeypatch):
    calls = []
    def failed_sync(_engine): raise RuntimeError('Synthetic sync failure')
    monkeypatch.setattr(cycle, 'marketplace_tick', failed_sync)
    monkeypatch.setattr(cycle, 'anomalies_tick', lambda engine: calls.append(engine) or {'found': 0})
    result = cycle.run_cycle(worker_engine)
    assert result['anomalies']['status'] == 'waiting_for_sync' and calls == []
    monkeypatch.setattr(cycle, 'marketplace_tick', lambda engine: {})
    assert cycle.run_cycle(worker_engine)['errors'] == {}
    assert calls == [worker_engine]


def test_scheduler_failure_rolls_back_rule_but_delivery_and_scan_commit_then_recovers(worker_engine,monkeypatch):
    original=automation.run_rule
    def failing_rule(db,*args,**kwargs):
        original(db,*args,**kwargs);db.flush()
        raise ValueError('private customer token=secret')
    monkeypatch.setattr(automation,'run_rule',failing_rule)
    result=cycle.run_cycle(worker_engine)
    assert result['errors']=={'scheduler':'INVALID_EVENT'}
    assert 'secret' not in str(result)
    with Session(worker_engine) as db:
        assert sources(db)=={'token_expiring'}
        assert db.get(Rule,'rule').last_run_at is None
        assert db.get(OutboxEvent,'event').processed_at is not None
        assert health(db,'one')['worker']['status']=='failed'
    monkeypatch.setattr(automation,'run_rule',original)
    assert cycle.run_cycle(worker_engine)['errors']=={}
    with Session(worker_engine) as db:
        assert sources(db)=={'stock_low','token_expiring'}
        assert db.get(Rule,'rule').last_run_at is not None
        assert health(db,'one')['worker']['status']=='succeeded'
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='event'))==1


def test_scan_failure_rolls_back_scan_only_preserves_earlier_stages_and_recovers(worker_engine,monkeypatch):
    original=event_worker.exception_task
    def failing_scan(db,*args,**kwargs):
        original(db,*args,**kwargs);db.flush()
        raise RuntimeError('secret_ref=vault://private')
    monkeypatch.setattr(event_worker,'exception_task',failing_scan)
    assert cycle.run_cycle(worker_engine)['errors']=={'scan':'HANDLER_ERROR'}
    with Session(worker_engine) as db:
        assert sources(db)=={'stock_low'}
        assert db.get(OutboxEvent,'event').processed_at is not None
        assert db.get(Rule,'rule').last_run_at is not None
    monkeypatch.setattr(event_worker,'exception_task',original)
    assert cycle.run_cycle(worker_engine)['errors']=={}
    with Session(worker_engine) as db:
        assert sources(db)=={'stock_low','token_expiring'}
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='event'))==1


def test_lost_delivery_connection_rolls_back_delivery_while_other_stages_commit(worker_engine,monkeypatch):
    original=event_worker._handle_event
    def lost_connection(db,event):
        original(db,event);db.flush()
        raise DBAPIError('private query',{},Exception('token'),connection_invalidated=True)
    monkeypatch.setattr(event_worker,'_handle_event',lost_connection)
    assert cycle.run_cycle(worker_engine)['errors']=={'delivery':'DATABASE_ERROR'}
    with Session(worker_engine) as db:
        assert sources(db)=={'stock_low','token_expiring'}
        assert db.get(OutboxEvent,'event').processed_at is None
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='event'))==0
        assert db.scalar(select(func.count()).select_from(QueueDelivery))==0
    monkeypatch.setattr(event_worker,'_handle_event',original)
    assert cycle.run_cycle(worker_engine)['delivery']['processed']==1


def test_actual_grouped_notification_poison_savepoint_and_recovery_tenant_heartbeat(worker_engine,monkeypatch):
    assert event_worker.operations_delivery_tick(worker_engine)['processed']==1
    with Session(worker_engine) as db:
        db.add(OutboxEvent(id='poison',tenant_id='one',event_type='sku.created',payload={'sku_id':'sku'},created_at=now()-timedelta(minutes=2)))
        db.add(OutboxEvent(id='other',tenant_id='two',event_type='sku.created',payload={'sku_id':'different'}))
        db.commit()
    original=event_worker._handle_event
    def poison(db,event):
        original(db,event);db.flush()
        if event.id=='poison':raise ValueError('token=never-display')
    monkeypatch.setattr(event_worker,'_handle_event',poison)
    result=cycle.run_cycle(worker_engine)
    assert result['errors']=={} and result['delivery']['failed']==1 and result['delivery']['processed']==1
    with Session(worker_engine) as db:
        notification=db.scalar(select(Notification).where(Notification.tenant_id=='one',Notification.kind=='event'))
        assert notification.event_count==1
        assert db.get(OutboxEvent,'poison').processed_at is None
        own=health(db,'one');other=health(db,'two')
        assert {key:own['worker']['cycles'][0]['summary'][key] for key in ('processed','failed','dead')}=={'processed':0,'failed':1,'dead':0}
        assert {key:other['worker']['cycles'][0]['summary'][key] for key in ('processed','failed','dead')}=={'processed':1,'failed':0,'dead':0}
        assert 'never-display' not in str(own)
        delivery=db.scalar(select(QueueDelivery).where(QueueDelivery.event_id=='poison'))
        delivery.next_attempt_at=now()-timedelta(seconds=1);db.commit()
    monkeypatch.setattr(event_worker,'_handle_event',original)
    assert cycle.run_cycle(worker_engine)['delivery']['processed']==1
    assert cycle.run_cycle(worker_engine)['delivery']['processed']==0
    with Session(worker_engine) as db:
        assert db.scalar(select(Notification).where(Notification.tenant_id=='one',Notification.kind=='event')).event_count==2
        assert db.scalar(select(QueueDelivery).where(QueueDelivery.event_id=='poison')).total_attempts==2


@pytest.mark.parametrize('hook,code',[('begin_cycle','heartbeat_start'),('finish_cycle','heartbeat_finish')])
def test_heartbeat_failure_does_not_block_business_stage_commits(worker_engine,monkeypatch,hook,code):
    def unavailable(*args,**kwargs):raise RuntimeError('private heartbeat stack')
    monkeypatch.setattr(cycle,hook,unavailable)
    result=cycle.run_cycle(worker_engine)
    assert result['errors']=={code:'HANDLER_ERROR'}
    with Session(worker_engine) as db:
        assert sources(db)=={'stock_low','token_expiring'}
        assert db.get(OutboxEvent,'event').processed_at is not None
        assert health(db,'one')['worker']['status']==('unknown' if hook=='begin_cycle' else 'running')


def test_stage_failure_is_visible_without_blocking_finance_and_last_success_is_preserved(worker_engine,monkeypatch):
    monkeypatch.setenv('TELEGRAM_POLL_IN_SHARED_WORKER', 'true')
    monkeypatch.setattr(cycle,'telegram_menu_tick',lambda _: {'status':'complete','handled':0})
    assert cycle.run_cycle(worker_engine)['errors']=={}
    with Session(worker_engine) as db:
        first=next(row for row in health(db,'one')['worker']['stages'] if row['stage']=='telegram_menu')
        assert first['status']=='succeeded' and first['last_success_at']
    monkeypatch.setattr(cycle,'telegram_menu_tick',lambda _: {'status':'telegram_unavailable','error_code':409,'diagnostic_code':'TELEGRAM_CONFLICT','token':'private'})
    assert cycle.run_cycle(worker_engine)['errors']=={'telegram_menu':'TELEGRAM_CONFLICT'}
    with Session(worker_engine) as db:
        data=health(db,'one');stage=next(row for row in data['worker']['stages'] if row['stage']=='telegram_menu')
        assert stage['error_code']=='TELEGRAM_CONFLICT' and stage['http_status']==409
        assert stage['last_success_at']==first['last_success_at'] and stage['last_failure_at']
        assert next(row for row in data['worker']['stages'] if row['stage']=='scheduler')['status']=='succeeded'
        assert 'private' not in str(data)
    monkeypatch.setattr(cycle,'telegram_menu_tick',lambda _: {'status':'disabled'})
    cycle.run_cycle(worker_engine)
    with Session(worker_engine) as db:
        stage=next(row for row in health(db,'one')['worker']['stages'] if row['stage']=='telegram_menu')
        assert stage['status']=='disabled' and stage['last_success_at']==first['last_success_at']
