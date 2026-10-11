from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from ..models import Task, now
from ..workspace_models import Customer, Deal, CRMActivity
from ..services.employee_references import referenced_employees
from ..security import db_session, require
from ..services.operations import owned, claim, emit, money
from ..services.audit import log
from ..services.task_transitions import change_status, record_created
from ..services.task_access import assignee, can_work

router = APIRouter(prefix='/crm', tags=['crm'])


class CustomerInput(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    company: str = Field(default='', max_length=200)
    email: str = Field(default='', max_length=200)
    phone: str = Field(default='', max_length=60)
    source: str = Field(default='manual', min_length=1, max_length=120)
    note: str = Field(default='', max_length=4000)

    @field_validator('name')
    @classmethod
    def clean(cls, value):
        if len(value.strip()) < 2: raise ValueError('Введите имя или название клиента')
        return value.strip()

    @field_validator('email')
    @classmethod
    def email_format(cls, value):
        value = value.strip()
        if value and ('@' not in value or '.' not in value.split('@')[-1] or any(c.isspace() for c in value)):
            raise ValueError('Проверьте email')
        return value


def customer_dict(c):
    return {k: getattr(c, k) for k in ('id', 'name', 'company', 'email', 'phone', 'source', 'note', 'active', 'version')}


@router.get('/customers')
def customers(user=Depends(require('crm.read')), db=Depends(db_session)):
    return [customer_dict(c) for c in db.scalars(select(Customer).where(Customer.tenant_id == user['tenant_id']).order_by(Customer.name))]


@router.post('/customers', status_code=201)
def customer_create(body: CustomerInput, user=Depends(require('crm.write')), db=Depends(db_session)):
    c = Customer(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(c); db.flush()
    log(db, user, 'crm.customer_created', {'id': c.id})
    db.commit()
    return customer_dict(c)


class CustomerEdit(CustomerInput):
    version: int = Field(ge=1)
    active: bool


@router.put('/customers/{customer_id}')
def customer_edit(customer_id: str, body: CustomerEdit, user=Depends(require('crm.write')), db=Depends(db_session)):
    c = owned(db, Customer, customer_id, user['tenant_id'])
    claim(db, c, body.version)
    for k,v in body.model_dump(exclude={'version'}).items(): setattr(c,k,v)
    log(db, user, 'crm.customer_updated', {'id': c.id, 'active': c.active})
    db.commit()
    return customer_dict(c)


class DealInput(BaseModel):
    customer_id: str
    title: str = Field(min_length=3, max_length=200)
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    owner_role: Literal['product_manager', 'marketplace_manager'] = 'marketplace_manager'
    assignee_id: str | None = None
    expected_on: date


def check_owner(db, deal, user):
    if not can_work(db, Task(role=deal.owner_role, assignee_id=deal.assignee_id), user):
        raise HTTPException(403, 'Сделку изменяет ответственный или руководитель')


@router.post('/deals', status_code=201)
def deal_create(body: DealInput, user=Depends(require('crm.write')), db=Depends(db_session)):
    c = owned(db, Customer, body.customer_id, user['tenant_id'])
    if not c.active: raise HTTPException(422, 'Клиент архивирован')
    if body.assignee_id: assignee(db, body.assignee_id, body.owner_role, user['tenant_id'])
    check_owner(db, body, user)
    d = Deal(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(d); db.flush()
    log(db, user, 'crm.deal_created', {'id': d.id, 'customer_id': c.id, 'amount': str(d.amount)})
    db.commit()
    return {'id': d.id, 'version': d.version}


@router.get('/deals')
def deals(user=Depends(require('crm.read')), db=Depends(db_session)):
    clients = {c.id:c for c in db.scalars(select(Customer).where(Customer.tenant_id == user['tenant_id']))}
    rows = list(db.scalars(select(Deal).where(Deal.tenant_id == user['tenant_id']).order_by(Deal.expected_on)))
    people = referenced_employees(db, user['tenant_id'], (row.assignee_id for row in rows))
    result = []
    total = Decimal(0); won = Decimal(0)
    for d in rows:
        item = {k:getattr(d,k) for k in ('id','customer_id','title','stage','owner_role','assignee_id','expected_on','loss_reason','version')}
        item.update(amount=str(money(d.amount)),customer_name=clients[d.customer_id].name,assignee_name=people[d.assignee_id].name if d.assignee_id in people else None,can_update=can_work(db,Task(role=d.owner_role,assignee_id=d.assignee_id),user,employee=people.get(d.assignee_id)))
        result.append(item)
        if d.stage not in ('won','lost'): total += d.amount
        if d.stage == 'won': won += d.amount
    return {'rows':result,'open_amount':str(money(total)),'won_amount':str(money(won)), 'currency':'RUB'}


class DealEdit(DealInput):
    version: int = Field(ge=1)


@router.put('/deals/{deal_id}')
def deal_edit(deal_id: str,body: DealEdit,user=Depends(require('crm.write')),db=Depends(db_session)):
    d=owned(db,Deal,deal_id,user['tenant_id']);check_owner(db,d,user)
    if d.stage in ('won','lost'): raise HTTPException(422,'Закрытая сделка не редактируется')
    customer=owned(db,Customer,body.customer_id,user['tenant_id'])
    if not customer.active and customer.id!=d.customer_id: raise HTTPException(422,'Клиент архивирован')
    if body.assignee_id: assignee(db,body.assignee_id,body.owner_role,user['tenant_id'])
    check_owner(db,body,user)
    claim(db,d,body.version)
    changed_owner=(d.owner_role,d.assignee_id)!=(body.owner_role,body.assignee_id)
    for key,value in body.model_dump(exclude={'version'}).items(): setattr(d,key,value)
    if changed_owner:
        ids=list(db.scalars(select(CRMActivity.task_id).where(CRMActivity.tenant_id==user['tenant_id'],CRMActivity.deal_id==d.id,CRMActivity.task_id.is_not(None))))
        for t in db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],Task.id.in_(ids),Task.status.not_in(['done','cancelled'])).with_for_update()):
            claim(db,t,t.version);t.role=d.owner_role;t.assignee_id=d.assignee_id
    log(db,user,'crm.deal_updated',{'id':d.id,'version':d.version,'owner_role':d.owner_role,'assignee_id':d.assignee_id,'amount':str(d.amount)})
    db.commit()
    return {'version':d.version}


class DealAction(BaseModel):
    version: int = Field(ge=1)
    stage: Literal['new','qualified','proposal','negotiation','won','lost']
    reason: str = Field(default='',max_length=2000)


@router.patch('/deals/{deal_id}')
def deal_stage(deal_id: str, body: DealAction, user=Depends(require('crm.write')), db=Depends(db_session)):
    d = owned(db, Deal, deal_id, user['tenant_id']); check_owner(db,d,user)
    allowed = {'new':{'qualified','lost'},'qualified':{'proposal','lost'},'proposal':{'negotiation','lost'},'negotiation':{'won','lost'},'won':set(),'lost':{'new'}}
    if body.stage not in allowed[d.stage]: raise HTTPException(422,'Недопустимый переход сделки')
    if (body.stage=='lost' or d.stage=='lost') and not body.reason.strip(): raise HTTPException(422,'Укажите причину решения')
    claim(db,d,body.version); previous=d.stage; d.stage=body.stage
    d.loss_reason=body.reason if body.stage=='lost' else ''
    if body.stage in ('won','lost'):
        ids = list(db.scalars(select(CRMActivity.task_id).where(CRMActivity.tenant_id==user['tenant_id'],CRMActivity.deal_id==d.id,CRMActivity.task_id.is_not(None))))
        for t in db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],Task.id.in_(ids),Task.status.not_in(['done','cancelled'])).with_for_update().execution_options(populate_existing=True)):
            change_status(db,t,t.version,'cancelled',mode='domain_condition',source_kind='crm.deal_terminal',actor=user.get('id') or None)
    log(db,user,'crm.deal_stage_changed',{'id':d.id,'from':previous,'to':d.stage,'reason':body.reason})
    emit(db,user['tenant_id'],'crm.deal_changed',{'deal_id':d.id,'stage':d.stage})
    db.commit()
    return {'version':d.version,'stage':d.stage}


class ActivityInput(BaseModel):
    kind: Literal['note','call','meeting']
    text: str = Field(min_length=3,max_length=4000)
    due_days: int = Field(default=2,ge=1,le=365)


@router.get('/deals/{deal_id}/activities')
def activities(deal_id: str,user=Depends(require('crm.read')),db=Depends(db_session)):
    owned(db,Deal,deal_id,user['tenant_id'])
    result=[]
    for a in db.scalars(select(CRMActivity).where(CRMActivity.tenant_id==user['tenant_id'],CRMActivity.deal_id==deal_id).order_by(CRMActivity.created_at.desc())):
        task=db.get(Task,a.task_id) if a.task_id else None
        result.append({**{k:getattr(a,k) for k in ('id','kind','text','task_id','actor','created_at')},'task_status':task.status if task and task.tenant_id==user['tenant_id'] else None})
    return result


@router.post('/deals/{deal_id}/activities',status_code=201)
def activity_create(deal_id: str,body: ActivityInput,user=Depends(require('crm.write')),db=Depends(db_session)):
    d=owned(db,Deal,deal_id,user['tenant_id']); check_owner(db,d,user)
    if d.stage in ('won','lost') and body.kind!='note': raise HTTPException(422,'Сделка закрыта; доступна только заметка')
    if body.kind!='note' and d.assignee_id: assignee(db,d.assignee_id,d.owner_role,user['tenant_id'])
    a=CRMActivity(tenant_id=user['tenant_id'],deal_id=d.id,kind=body.kind,text=body.text,actor=user['id'])
    db.add(a);db.flush()
    if body.kind!='note':
        t=Task(tenant_id=user['tenant_id'],title=('Позвонить: ' if body.kind=='call' else 'Встреча: ')+d.title[:180],role=d.owner_role,assignee_id=d.assignee_id,source='crm_followup',object_ref=a.id,due_at=now()+timedelta(days=body.due_days))
        db.add(t);record_created(db,t,mode="domain_condition",source_kind="crm.followup_created",actor=user.get("id") or None);a.task_id=t.id
    log(db,user,'crm.activity_created',{'deal_id':d.id,'id':a.id,'kind':a.kind,'task_id':a.task_id})
    db.commit()
    return {'id':a.id,'task_id':a.task_id}
