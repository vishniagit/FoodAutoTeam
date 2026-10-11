from datetime import timedelta
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU,Task,Notification,now
from apps.api.workspace_models import QualityDocument,OutboxEvent,Supplier
from apps.api.rfq_models import RFQRequest
from apps.api.quality_expiry_models import QualityExpiryPolicy,QualityExpiryMilestone
from apps.api.services.event_worker import operations_tick
from test_api import client


def test_real_worker_delivers_quality_milestone_once(client):
    engine=app.state.engine;today=now().date()
    with Session(engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        db.add(QualityDocument(id='quality-worker',tenant_id='demo',sku_id=sku.id,kind='declaration',number='DOC-WORKER',valid_from=today-timedelta(days=100),valid_until=today+timedelta(days=25),file_ref='manual-reference'))
        db.add(QualityExpiryPolicy(tenant_id='demo',routes={'60':'product_manager','30':'logistician','7':'head','0':'admin'}))
        db.commit()
    assert operations_tick(engine)==0
    assert operations_tick(engine)==1
    assert operations_tick(engine)==0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(QualityExpiryMilestone))==2
        notices=list(db.scalars(select(Notification).where(Notification.kind=='quality.expiry')))
        assert len(notices)==1 and notices[0].role=='logistician'
        task=db.scalar(select(Task).where(Task.source=='quality_doc_expiring'))
        assert task.role=='logistician'
        assert db.scalar(select(OutboxEvent).where(OutboxEvent.event_type=='quality.expiry_milestone')).processed_at is not None


def test_real_worker_rfq_reminder_no_regrowth(client):
    engine=app.state.engine
    with Session(engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        from apps.api.services.rfq import source_snapshot
        supplier=Supplier(tenant_id='demo',name='Worker Supplier',country='RU',language='Русский',lead_days=5,moq=1,pack_size=1);db.add(supplier);db.flush()
        source=source_snapshot(db,'demo',supplier.id,sku.id)
        db.add(RFQRequest(id='rfq-worker',tenant_id='demo',sku_id=sku.id,supplier_id=supplier.id,quantity=10,
            deadline_at=now()-timedelta(days=1),conditions='Ручное ТЗ',conditions_source='Технолог',source_snapshot=source,text='Сохранённый запрос',status='waiting',cycle=1,creator='test',idempotency_key='rfq-worker-key',fingerprint='a'*64))
        db.commit()
    operations_tick(engine);operations_tick(engine)
    with Session(engine) as db:
        rows=list(db.scalars(select(Task).where(Task.source=='rfq_response_overdue')))
        assert len(rows)==1 and rows[0].object_ref=='rfq-worker:1'
        rows[0].status='done';db.commit()
    operations_tick(engine)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='rfq_response_overdue'))==1
