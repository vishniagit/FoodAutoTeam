from datetime import timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU,Task,Notification,Audit,now
from apps.api.workspace_models import QualityDocument,OutboxEvent
from apps.api.quality_expiry_models import QualityExpiryPolicy,QualityExpiryMilestone
from apps.api.services.quality_expiry import scan_quality_expiry,handler_quality_expiry_event,EVENT_TYPE
from apps.api.services.queue_health import process_batch
from apps.api.security import actor
from test_api import client,login


def document(days,tenant='demo',number='EXPIRY-TEST'):
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id==tenant))
        if sku is None:
            sku=SKU(tenant_id=tenant,code='EXPIRY-SKU',name='Синтетический товар',category='Тест',stock=0,price=Decimal(10),cost=Decimal(1));db.add(sku);db.flush()
        row=QualityDocument(tenant_id=tenant,sku_id=sku.id,kind='certificate',number=number,
            valid_from=now().date()-timedelta(days=365),valid_until=now().date()+timedelta(days=days),file_ref='manual-source-no-fetch')
        db.add(row);db.commit();return row.id


def config(**extra):return {'version':0,'enabled':True,'routes':{'60':'product_manager','30':'logistician','7':'head','0':'admin'},**extra}


def scan(tenant='demo',today=None):
    with Session(app.state.engine) as db:
        result=scan_quality_expiry(db,tenant,today);db.commit();return result


def deliver(today=None):
    with Session(app.state.engine) as db:
        result=process_batch(db,lambda db,event:handler_quality_expiry_event(db,event,today));db.commit();return result


@pytest.mark.parametrize('days,threshold,skipped',[(61,None,0),(60,60,0),(31,60,0),(30,30,1),(8,30,1),(7,7,2),(1,7,2),(0,0,3),(-5,0,3)])
def test_boundaries_and_backlog_create_only_one_actionable_alert(client,days,threshold,skipped):
    login(client);identity=document(days);result=scan()
    assert result['backlog_skipped']==skipped
    assert result['triggered']==(0 if threshold is None else 1)
    with Session(app.state.engine) as db:
        milestones=db.scalars(select(QualityExpiryMilestone).where(QualityExpiryMilestone.document_id==identity)).all()
        assert len(milestones)==skipped+(threshold is not None)
        actionable=[row for row in milestones if row.mode=='triggered']
        assert not actionable if threshold is None else actionable[0].threshold==threshold
        assert len(db.scalars(select(Task).where(Task.source=='quality_doc_expiring')).all())==(threshold is not None)
        assert len(db.scalars(select(OutboxEvent).where(OutboxEvent.event_type==EVENT_TYPE)).all())==(threshold is not None)


def test_legacy_task_reused_and_completed_alert_not_recreated_on_same_milestone(client):
    login(client);identity=document(20)
    with Session(app.state.engine) as db:
        task=Task(tenant_id='demo',source='quality_doc_expiring',object_ref=identity,title='Старое оповещение',role='product_manager',due_at=now()+timedelta(days=1));db.add(task);db.commit();task_id=task.id
    assert scan()['tasks_created']==0
    with Session(app.state.engine) as db:
        task=db.get(Task,task_id);task.status='done';db.commit()
    assert scan()['triggered']==0
    with Session(app.state.engine) as db:assert len(db.scalars(select(Task).where(Task.source=='quality_doc_expiring')).all())==1


def test_renewed_future_date_closes_task_and_obsolete_pending_event(client):
    login(client);identity=document(6);scan()
    with Session(app.state.engine) as db:
        old=db.scalar(select(QualityExpiryMilestone).where(QualityExpiryMilestone.mode=='triggered'));snapshot=dict(old.evidence);old_id=old.id
        doc=db.get(QualityDocument,identity);doc.valid_until=now().date()+timedelta(days=100);db.commit()
    assert scan()['resolved']==1
    assert deliver()['processed']==1
    with Session(app.state.engine) as db:
        assert db.get(QualityExpiryMilestone,old_id).evidence==snapshot
        assert not db.scalars(select(Notification).where(Notification.kind=='quality.expiry')).all()
        assert db.scalar(select(Task).where(Task.source=='quality_doc_expiring')).status=='done'


def test_renewal_within_threshold_resets_once_and_resolves_old_notifications(client):
    login(client);identity=document(0);scan();deliver()
    with Session(app.state.engine) as db:
        old_task=db.scalar(select(Task).where(Task.source=='quality_doc_expiring')).id
        db.get(QualityDocument,identity).valid_until=now().date()+timedelta(days=30);db.commit()
    result=scan();assert result['resolved']==1 and result['tasks_created']==1
    assert scan()['resolved']==0 and scan()['tasks_created']==0
    with Session(app.state.engine) as db:
        assert db.get(Task,old_task).status=='done'
        assert len(db.scalars(select(Task).where(Task.source=='quality_doc_expiring')).all())==2
        assert db.scalar(select(Notification).where(Notification.kind=='quality.expiry')).resolved_at is not None


def test_pending_older_threshold_suppressed_after_more_urgent_escalation(client):
    login(client);document(60);scan();scan(today=now().date()+timedelta(days=30))
    result=deliver(today=now().date()+timedelta(days=30));assert result['processed']==2
    with Session(app.state.engine) as db:
        notices=db.scalars(select(Notification).where(Notification.kind=='quality.expiry')).all();assert len(notices)==1
        assert 'порог 30 дней' in notices[0].title


def test_handler_rejects_tampered_payload_and_foreign_proof_without_notification(client):
    login(client);document(59);scan()
    with Session(app.state.engine) as db:
        event=db.scalar(select(OutboxEvent).where(OutboxEvent.event_type==EVENT_TYPE));original=dict(event.payload)
        event.payload=original|{'title':'Untrusted notification title'}
        with pytest.raises(ValueError):handler_quality_expiry_event(db,event)
        event.payload=original;event.tenant_id='foreign'
        with pytest.raises(ValueError):handler_quality_expiry_event(db,event)
        db.rollback()
        assert not db.scalars(select(Notification).where(Notification.kind=='quality.expiry')).all()


def test_handler_retry_rolls_back_notification_and_retry_event_then_deduplicates(client):
    login(client);document(59);scan()
    with Session(app.state.engine) as db:
        def failed(db,event):
            handler_quality_expiry_event(db,event);db.flush();raise RuntimeError('temporary failure')
        result=process_batch(db,failed);db.commit();assert result['failed']==1
        assert not db.scalars(select(Notification).where(Notification.kind=='quality.expiry')).all()
        assert db.scalar(select(OutboxEvent).where(OutboxEvent.event_type==EVENT_TYPE)).processed_at is None
    with Session(app.state.engine) as db:
        result=process_batch(db,handler_quality_expiry_event,instant=now()+timedelta(seconds=31));db.commit();assert result['processed']==1
        assert len(db.scalars(select(Notification).where(Notification.kind=='quality.expiry')).all())==1


def test_scanner_failure_rolls_back_task_milestone_and_event(client,monkeypatch):
    login(client);document(6)
    def fail(*args,**kwargs):raise RuntimeError('task failure')
    monkeypatch.setattr('apps.api.services.quality_expiry.exception_task',fail)
    with Session(app.state.engine) as db:
        with pytest.raises(RuntimeError):scan_quality_expiry(db,'demo')
        db.rollback()
        assert not db.scalars(select(QualityExpiryMilestone)).all()
        assert not db.scalars(select(OutboxEvent).where(OutboxEvent.event_type==EVENT_TYPE)).all()
        assert not db.scalars(select(Task).where(Task.source=='quality_doc_expiring')).all()


def test_scanning_one_tenant_does_not_touch_foreign_sources_and_bad_sku(client):
    login(client);identity=document(59);foreign=document(5,'foreign')
    assert scan()['documents']==1
    with Session(app.state.engine) as db:
        assert not db.scalars(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id=='foreign')).all()
        db.get(QualityDocument,foreign).sku_id=db.get(QualityDocument,identity).sku_id;db.commit()
    assert scan('foreign')['invalid_sources']==1


def test_global_scan_uses_same_tenant_policy_first_path_and_deduplicates(client,monkeypatch):
    login(client);document(59);document(5,'foreign')
    from apps.api.services import quality_expiry
    original=quality_expiry.scan_quality_expiry;calls=[]
    def recording(db,tenant=None,today=None,expected_policy_version=None):
        calls.append(tenant);return original(db,tenant,today,expected_policy_version)
    monkeypatch.setattr(quality_expiry,'scan_quality_expiry',recording)
    with Session(app.state.engine) as db:
        result=recording(db);assert result['documents']==2 and result['triggered']==2;db.commit()
    assert calls==[None,'demo','foreign']
    with Session(app.state.engine) as db:
        repeated=recording(db);assert repeated['triggered']==0 and repeated['events_created']==0;db.commit()
        assert len(db.scalars(select(Task).where(Task.source=='quality_doc_expiring')).all())==2
