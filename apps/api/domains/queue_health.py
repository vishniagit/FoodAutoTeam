import hashlib,json
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select,update
from sqlalchemy.exc import IntegrityError
from ..models import now
from ..workspace_models import OutboxEvent
from ..queue_models import QueueSettings,QueueDelivery
from ..security import db_session,require
from ..services.audit import log
from ..services.operations import owned,claim
from ..services.queue_health import health,settings_dict

router=APIRouter(prefix='/queue-health',tags=['queue-health'])


class Settings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    batch_size:int=Field(default=100,ge=1,le=100,strict=True)
    max_attempts:int=Field(default=5,ge=1,le=10,strict=True)
    max_requeues:int=Field(default=3,ge=0,le=10,strict=True)
    retry_seconds:int=Field(default=30,ge=1,le=600,strict=True)
    retry_cap_seconds:int=Field(default=300,ge=1,le=3600,strict=True)
    heartbeat_stale_seconds:int=Field(default=90,ge=30,le=3600,strict=True)

    @model_validator(mode='after')
    def retry_cap(self):
        if self.retry_cap_seconds<self.retry_seconds:raise ValueError('Максимальная пауза должна быть не меньше начальной')
        return self


class Requeue(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    idempotency_key:str=Field(min_length=3,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    reason:str=Field(min_length=3,max_length=1000)


@router.get('')
def get_health(response:Response,user=Depends(require('audit.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return health(db,user['tenant_id'])


@router.put('/settings')
def save_settings(body:Settings,user=Depends(require('automation.write')),db=Depends(db_session)):
    row=db.scalar(select(QueueSettings).where(QueueSettings.tenant_id==user['tenant_id']))
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0:raise HTTPException(409,'Настройки изменились')
        row=QueueSettings(tenant_id=user['tenant_id'],**values);db.add(row)
    else:
        changed=db.execute(update(QueueSettings).where(QueueSettings.id==row.id,QueueSettings.tenant_id==user['tenant_id'],
            QueueSettings.version==body.version).values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Настройки изменились')
    log(db,user,'queue.settings_updated',body.model_dump())
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Настройки уже созданы')
    db.refresh(row);return settings_dict(row)


@router.post('/deliveries/{identity}/requeue')
def requeue(identity:str,body:Requeue,user=Depends(require('automation.write')),db=Depends(db_session)):
    initial=db.scalar(select(QueueDelivery).where(QueueDelivery.id==identity,QueueDelivery.tenant_id==user['tenant_id']))
    if not initial:raise HTTPException(404,'Доставка не найдена')
    # Same lock order as the subscriber: outbox event, then delivery state.
    event=owned(db,OutboxEvent,initial.event_id,user['tenant_id'])
    row=db.scalar(select(QueueDelivery).where(QueueDelivery.id==identity,QueueDelivery.tenant_id==user['tenant_id'])
        .with_for_update().execution_options(populate_existing=True))
    request_key=hashlib.sha256(json.dumps(body.model_dump(),sort_keys=True).encode()).hexdigest()
    if row.last_requeue_key==body.idempotency_key:
        if row.last_requeue_fingerprint!=request_key:raise HTTPException(409,'Ключ уже использован с другими данными')
        return {'id':row.id,'version':row.version,'unchanged':True,'state':row.state}
    if len(body.reason.strip())<3:raise HTTPException(422,'Укажите причину повторной обработки')
    if event.processed_at is not None:raise HTTPException(422,'Событие уже обработано')
    if row.state!='dead':raise HTTPException(422,'Повторная постановка доступна для dead-letter')
    config=settings_dict(db.scalar(select(QueueSettings).where(QueueSettings.tenant_id==user['tenant_id'])))
    if row.requeues>=config['max_requeues']:raise HTTPException(422,'Исчерпан лимит ручных повторов; требуется расследование')
    claim(db,row,body.version)
    row.state='pending';row.attempts=0;row.next_attempt_at=now();row.requeues+=1;row.last_requeue_key=body.idempotency_key
    row.last_requeue_fingerprint=request_key
    log(db,user,'queue.requeued',{'delivery_id':row.id,'event_id':event.id,'reason':body.reason.strip(),
        'key':body.idempotency_key,'version':row.version})
    db.commit();return {'id':row.id,'version':row.version,'unchanged':False,'state':row.state}
