from ..security import effective_roles
import hashlib
import json
from datetime import date, datetime, time, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import SKU, Task, now
from ..sample_models import SupplierSample
from ..workspace_models import Supplier
from ..security import db_session, require
from ..services.audit import log
from ..services.task_transitions import change_status
from ..services.operations import owned, claim, exception_task
from ..services.task_access import assignee, can_work, _UNSET
from ..services.employee_references import referenced_employees

router = APIRouter(prefix='/samples', tags=['samples'])


class SampleInput(BaseModel):
    supplier_id: str
    sku_id: str
    assignee_id: str | None = None
    request_key: str = Field(min_length=8, max_length=100)
    quantity: int = Field(ge=1, le=10000)
    due_on: date
    criteria: list[str] = Field(min_length=1, max_length=20)
    note: str = Field(default='', max_length=4000)

    @field_validator('criteria')
    @classmethod
    def checklist(cls, values):
        values = [v.strip() for v in values]
        if any(len(v) < 3 or len(v) > 200 for v in values) or len({v.casefold() for v in values}) != len(values):
            raise ValueError('Критерии: 3–200 символов, без повторов')
        return values


def operational(db, sample, user, *, employee=_UNSET):
    return can_work(db, Task(role='buyer', assignee_id=sample.assignee_id), user, employee=employee)


def decision_access(user):
    return bool(effective_roles(user) & {'product_manager', 'head', 'admin'})


def serialize(db, sample, user, *, employee=_UNSET):
    from ..services.supplier_research_samples import research_sample
    link = research_sample(db, sample)
    if link and not sample.supplier_id:
        from ..discovery_models import DiscoveryCandidate
        supplier = owned(db, DiscoveryCandidate, link.candidate_id, user['tenant_id'])
    else:
        supplier = owned(db, Supplier, sample.supplier_id, user['tenant_id'])
    sku = owned(db, SKU, sample.sku_id, user['tenant_id']) if sample.sku_id or not link else None
    person = referenced_employees(db, user['tenant_id'], [sample.assignee_id]).get(sample.assignee_id) if employee is _UNSET else employee
    person = person if person and person.tenant_id == user['tenant_id'] else None
    return {**{k:getattr(sample,k) for k in ('id','supplier_id','sku_id','assignee_id','quantity','due_on','criteria','note','tracking','status','evaluation','decision_reason','decided_by','history','version')},
            'supplier_name':supplier.name, 'sku_name':sku.name if sku else 'SKU ещё не связан', 'sku_code':sku.code if sku else '',
            'assignee_name':person.name if person else None, 'can_work':not link and operational(db,sample,user,employee=person), 'can_decide':not link and decision_access(user)}


def record(db, sample, user, action):
    sample.history = sample.history + [{'action':action,'actor':user['id'],'at':now().isoformat(),'version':sample.version}]
    log(db,user,'sample.'+action,{'id':sample.id,'status':sample.status,'version':sample.version})


def close_tasks(db, sample, kind):
    for task in db.scalars(select(Task).where(Task.tenant_id == sample.tenant_id, Task.source == kind, Task.object_ref == sample.id, Task.status.not_in(['done','cancelled'])).with_for_update().execution_options(populate_existing=True)):
        change_status(db,task,task.version,'done',mode='domain_condition',source_kind='sample.'+kind)


def work_task(db, sample, title):
    task = exception_task(db,sample.tenant_id,'sample_action',sample.id,title,'buyer')
    task.assignee_id = sample.assignee_id
    task.due_at = datetime.combine(sample.due_on,time(18),tzinfo=timezone.utc)


@router.get('')
def samples(user=Depends(require('samples.read')),db=Depends(db_session)):
    rows = list(db.scalars(select(SupplierSample).where(SupplierSample.tenant_id == user['tenant_id']).order_by(SupplierSample.created_at.desc())))
    people = referenced_employees(db, user['tenant_id'], (row.assignee_id for row in rows))
    return [serialize(db, sample, user, employee=people.get(sample.assignee_id)) for sample in rows]


@router.post('',status_code=201)
def create_sample(body:SampleInput,response:Response,user=Depends(require('samples.write')),db=Depends(db_session)):
    fingerprint = hashlib.sha256(json.dumps(body.model_dump(mode='json'),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    previous = db.scalar(select(SupplierSample).where(SupplierSample.tenant_id == user['tenant_id'],SupplierSample.request_key == body.request_key))
    if previous:
        if previous.request_hash != fingerprint: raise HTTPException(409,'Ключ запроса уже использован с другими данными')
        response.status_code = 200
        return serialize(db,previous,user)
    supplier = owned(db,Supplier,body.supplier_id,user['tenant_id'])
    sku = owned(db,SKU,body.sku_id,user['tenant_id'])
    if supplier.status == 'blocked' or sku.status == 'archived': raise HTTPException(422,'Поставщик заблокирован или товар архивирован')
    if body.assignee_id:
        person = assignee(db,body.assignee_id,'buyer',user['tenant_id'])
        if not effective_roles(user) & {'head','admin'} and (person.subject != user['id'] or 'buyer' not in effective_roles(user)):
            raise HTTPException(403,'Другого исполнителя назначает руководитель')
    if body.due_on < now().date(): raise HTTPException(422,'Срок запроса не может быть в прошлом')
    sample = SupplierSample(tenant_id=user['tenant_id'],request_hash=fingerprint,**body.model_dump())
    db.add(sample)
    try: db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Запрос уже создаётся. Повторите с тем же ключом')
    record(db,sample,user,'requested')
    work_task(db,sample,'Запросить и отследить образец: '+sku.code)
    db.commit()
    return serialize(db,sample,user)


class Progress(BaseModel):
    version: int = Field(ge=1)
    action: Literal['shipped','received']
    tracking: str = Field(default='',max_length=200)


class Assignment(BaseModel):
    version: int = Field(ge=1)
    assignee_id: str | None = None


@router.put('/{sample_id}/assignment')
def assign_sample(sample_id:str,body:Assignment,user=Depends(require('samples.write')),db=Depends(db_session)):
    sample = owned(db,SupplierSample,sample_id,user['tenant_id'])
    from ..services.supplier_research_samples import research_sample
    if research_sample(db, sample): raise HTTPException(422,'Управляйте образцом из карточки идеи')
    if not effective_roles(user) & {'head','admin'}: raise HTTPException(403,'Ответственного меняет руководитель')
    if sample.status in {'evaluated','accepted','rejected'}: raise HTTPException(422,'Операционная работа с образцом уже завершена')
    if body.assignee_id: assignee(db,body.assignee_id,'buyer',user['tenant_id'])
    claim(db,sample,body.version)
    sample.assignee_id = body.assignee_id
    for task in db.scalars(select(Task).where(Task.tenant_id == sample.tenant_id,Task.source == 'sample_action',Task.object_ref == sample.id,Task.status.not_in(['done','cancelled']))):
        claim(db,task,task.version)
        task.assignee_id = body.assignee_id
    record(db,sample,user,'reassigned')
    db.commit()
    return serialize(db,sample,user)


@router.patch('/{sample_id}/progress')
def progress(sample_id:str,body:Progress,user=Depends(require('samples.write')),db=Depends(db_session)):
    sample = owned(db,SupplierSample,sample_id,user['tenant_id'])
    from ..services.supplier_research_samples import research_sample
    if research_sample(db, sample): raise HTTPException(422,'Управляйте образцом из карточки идеи')
    if not operational(db,sample,user): raise HTTPException(403,'Образец ведёт ответственный закупщик')
    if (sample.status,body.action) not in {('requested','shipped'),('shipped','received')}: raise HTTPException(422,'Недопустимый этап образца')
    if body.action == 'shipped' and len(body.tracking.strip()) < 3: raise HTTPException(422,'Укажите трек или реквизиты ручного отслеживания')
    claim(db,sample,body.version)
    sample.status = body.action
    if body.action == 'shipped': sample.tracking = body.tracking.strip()
    close_tasks(db,sample,'sample_action')
    work_task(db,sample,'Получить образец' if body.action == 'shipped' else 'Оценить образец по чек-листу')
    record(db,sample,user,body.action)
    db.commit()
    return serialize(db,sample,user)


class CriterionScore(BaseModel):
    criterion: str
    score: int = Field(ge=1,le=5)
    comment: str = Field(min_length=3,max_length=2000)

    @field_validator('comment')
    @classmethod
    def meaningful(cls,value):
        if len(value.strip()) < 3: raise ValueError('Добавьте комментарий к оценке')
        return value.strip()


class Evaluation(BaseModel):
    version: int = Field(ge=1)
    scores: list[CriterionScore] = Field(min_length=1,max_length=20)
    reason: str = Field(min_length=3,max_length=2000)


@router.post('/{sample_id}/evaluation')
def evaluate(sample_id:str,body:Evaluation,user=Depends(require('samples.write')),db=Depends(db_session)):
    sample = owned(db,SupplierSample,sample_id,user['tenant_id'])
    from ..services.supplier_research_samples import research_sample
    if research_sample(db, sample): raise HTTPException(422,'Управляйте образцом из карточки идеи')
    if not operational(db,sample,user): raise HTTPException(403,'Оценку заполняет ответственный закупщик')
    if sample.status != 'received': raise HTTPException(422,'Оценивать можно только полученный образец')
    if [s.criterion for s in body.scores] != sample.criteria or len(body.reason.strip()) < 3:
        raise HTTPException(422,'Оцените каждый критерий исходного чек-листа и укажите итог')
    claim(db,sample,body.version)
    sample.evaluation = {'scores':[s.model_dump() for s in body.scores],'reason':body.reason.strip(),'actor':user['id'],'at':now().isoformat()}
    sample.status = 'evaluated'
    close_tasks(db,sample,'sample_action')
    exception_task(db,sample.tenant_id,'sample_review',sample.id,'Принять решение по образцу','product_manager')
    record(db,sample,user,'evaluated')
    db.commit()
    return serialize(db,sample,user)


class Decision(BaseModel):
    version: int = Field(ge=1)
    action: Literal['accepted','rejected']
    reason: str = Field(min_length=3,max_length=2000)


@router.post('/{sample_id}/decision')
def decide(sample_id:str,body:Decision,user=Depends(require('samples.write')),db=Depends(db_session)):
    sample = owned(db,SupplierSample,sample_id,user['tenant_id'])
    from ..services.supplier_research_samples import research_sample
    if research_sample(db, sample): raise HTTPException(422,'Управляйте образцом из карточки идеи')
    if not decision_access(user): raise HTTPException(403,'Решение принимает продакт-менеджер или руководитель')
    if sample.status != 'evaluated': raise HTTPException(422,'Сначала нужна оценка образца')
    if len(body.reason.strip()) < 3: raise HTTPException(422,'Укажите обоснование решения')
    claim(db,sample,body.version)
    sample.status = body.action
    sample.decision_reason = body.reason.strip()
    sample.decided_by = user['id']
    close_tasks(db,sample,'sample_review')
    record(db,sample,user,body.action)
    db.commit()
    return serialize(db,sample,user)
