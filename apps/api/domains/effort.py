from ..security import effective_roles
import hashlib,json
from datetime import date
from decimal import Decimal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from sqlalchemy import select,update,or_
from sqlalchemy.exc import IntegrityError
from ..effort_models import EffortBaseline,TaskEffort
from ..models import Task,now
from ..security import ROLES,db_session,require
from ..services.audit import log
from ..services.operations import owned,claim
from ..services.task_access import can_work
from ..services.effort import BASIS,baseline_dict,baseline_for,report
from .task_types import CATALOG

router=APIRouter(prefix='/effort',tags=['effort'])


def manager(user):return bool(effective_roles(user)&{'head','admin'})


class BaselineInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    type_code:str=Field(min_length=1,max_length=80)
    role:str
    period_start:date
    period_end:date
    minutes_per_task:Decimal=Field(gt=0,le=100000,max_digits=10,decimal_places=2)
    sample_tasks:int=Field(ge=1,le=1000000)
    source_note:str=Field(min_length=3,max_length=2000)
    enabled:bool=True

    @model_validator(mode='after')
    def dates_and_roles(self):
        if self.period_end<self.period_start or self.period_end>now().date():raise ValueError('Укажите прошедший период базы аудита')
        if self.role not in ROLES or self.role=='viewer':raise ValueError('Укажите рабочую роль')
        return self

    @field_validator('source_note')
    @classmethod
    def meaningful(cls,value):
        if len(value.strip())<3:raise ValueError('Укажите источник замера или базы')
        return value.strip()


class BaselineUpdate(BaselineInput):version:int=Field(ge=1)


class Measurement(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_id:str
    task_version:int=Field(ge=1)
    operation_key:str=Field(min_length=1,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    idempotency_key:str=Field(min_length=3,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    worked_on:date
    minutes:Decimal=Field(gt=0,le=1440,max_digits=10,decimal_places=2)
    source_note:str=Field(min_length=3,max_length=2000)
    final_for_task:bool=False

    @field_validator('source_note')
    @classmethod
    def meaningful(cls,value):return BaselineInput.meaningful(value)


class Void(BaseModel):
    version:int=Field(ge=1)
    reason:str=Field(min_length=3,max_length=2000)


def measurement_dict(row):
    return {**{key:getattr(row,key) for key in ('id','task_id','operation_key','actor','role','type_code','worked_on',
        'source_note','final_for_task','task_snapshot','baseline_snapshot','status','void_reason','version')},
        'minutes':format(row.minutes,'.2f'),'basis':BASIS}


@router.get('/baselines')
def baselines(response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    query=select(EffortBaseline).where(EffortBaseline.tenant_id==user['tenant_id'])
    if not manager(user):query=query.where(EffortBaseline.role.in_(effective_roles(user)))
    return {'rows':[baseline_dict(row) for row in db.scalars(query.order_by(EffortBaseline.period_end.desc()))],
        'basis':BASIS,'types':[{'code':'manual','title':'Ручная задача'},*list(CATALOG.values())]}


def check_code(db,user,code):
    if code in CATALOG or code=='manual':return
    if not db.scalar(select(Task.id).where(Task.tenant_id==user['tenant_id'],or_(Task.source==code,Task.type_code==code)).limit(1)):
        raise HTTPException(422,'Тип не найден в каталоге или задачах организации')


@router.post('/baselines',status_code=201)
def create_baseline(body:BaselineInput,user=Depends(require('team.write')),db=Depends(db_session)):
    check_code(db,user,body.type_code)
    row=EffortBaseline(tenant_id=user['tenant_id'],**body.model_dump());db.add(row)
    log(db,user,'effort.baseline_created',body.model_dump(mode='json'))
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'База для этого периода уже существует')
    return baseline_dict(row)


@router.put('/baselines/{identity}')
def update_baseline(identity:str,body:BaselineUpdate,user=Depends(require('team.write')),db=Depends(db_session)):
    row=owned(db,EffortBaseline,identity,user['tenant_id']);check_code(db,user,body.type_code)
    claim(db,row,body.version)
    for key,value in body.model_dump(exclude={'version'}).items():setattr(row,key,value)
    log(db,user,'effort.baseline_updated',{'id':row.id,**body.model_dump(mode='json')})
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'База для этого периода уже существует')
    return baseline_dict(row)


@router.post('/measurements',status_code=201)
def measure(body:Measurement,user=Depends(require('tasks.write')),db=Depends(db_session)):
    task=owned(db,Task,body.task_id,user['tenant_id'])
    if not can_work(db,task,user):raise HTTPException(403,'Нет доступа к работе над задачей')
    key=hashlib.sha256(json.dumps(body.model_dump(mode='json'),sort_keys=True).encode()).hexdigest()
    existing=db.scalar(select(TaskEffort).where(TaskEffort.tenant_id==user['tenant_id'],
        or_(TaskEffort.idempotency_key==body.idempotency_key,
            (TaskEffort.task_id==body.task_id)&(TaskEffort.operation_key==body.operation_key))))
    if existing:
        if existing.request_fingerprint!=key or existing.actor!=user['id']:raise HTTPException(409,'Операция или ключ уже зарегистрированы с другими данными')
        return {**measurement_dict(existing),'unchanged':True}
    if task.version!=body.task_version:raise HTTPException(409,'Задача изменилась')
    if body.worked_on>now().date() or body.worked_on<task.created_at.date():raise HTTPException(422,'Дата работы должна быть между созданием задачи и сегодняшним днём')
    if body.final_for_task and task.status!='done':raise HTTPException(422,'Подтвердить полный замер можно после завершения задачи')
    if db.scalar(select(TaskEffort.id).where(TaskEffort.tenant_id==user['tenant_id'],TaskEffort.task_id==task.id,
        TaskEffort.status=='active',TaskEffort.final_for_task.is_(True))):raise HTTPException(422,'Полный замер уже подтверждён; сначала аннулируйте завершающую запись')
    row=TaskEffort(tenant_id=user['tenant_id'],**body.model_dump(exclude={'task_version'}),request_fingerprint=key,
        actor=user['id'],role=task.role,type_code=task.type_code or task.source,
        task_snapshot={'title':task.title,'version':task.version,'role':task.role,'type_code':task.type_code or task.source},
        baseline_snapshot=baseline_for(db,task,body.worked_on))
    db.add(row);log(db,user,'effort.measured',{'task_id':task.id,'operation_key':body.operation_key,'minutes':str(body.minutes),'worked_on':body.worked_on.isoformat(),'final_for_task':body.final_for_task})
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Замер этой операции уже сохранён')
    return {**measurement_dict(row),'unchanged':False}


@router.post('/measurements/{identity}/void')
def void(identity:str,body:Void,user=Depends(require('tasks.write')),db=Depends(db_session)):
    row=owned(db,TaskEffort,identity,user['tenant_id'])
    if row.actor!=user['id'] and not manager(user):raise HTTPException(403,'Аннулировать можно собственный замер')
    if len(body.reason.strip())<3:raise HTTPException(422,'Укажите причину аннулирования')
    if row.status!='active':raise HTTPException(422,'Замер уже аннулирован')
    claim(db,row,body.version);row.status='void';row.void_reason=body.reason.strip()
    log(db,user,'effort.voided',{'id':row.id,'reason':row.void_reason,'version':row.version});db.commit()
    return measurement_dict(row)


@router.get('/report')
def summary(response:Response,start:date|None=None,end:date|None=None,user=Depends(require('tasks.read')),db=Depends(db_session)):
    if start and end and end<start:raise HTTPException(422,'Неверный период')
    query=select(TaskEffort).where(TaskEffort.tenant_id==user['tenant_id'],TaskEffort.status=='active')
    if not manager(user):query=query.where(TaskEffort.actor==user['id'])
    if start:query=query.where(TaskEffort.worked_on>=start)
    if end:query=query.where(TaskEffort.worked_on<=end)
    rows=list(db.scalars(query.order_by(TaskEffort.created_at,TaskEffort.id)))
    response.headers['Cache-Control']='no-store'
    return {**report(db,user['tenant_id'],rows),'scope':'tenant' if manager(user) else 'own_measurements',
        'measurements':[measurement_dict(row) for row in rows]}
