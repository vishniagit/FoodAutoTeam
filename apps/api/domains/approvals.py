from ..security import effective_roles
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import Literal
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..models import Approval, ApprovalDecision, ApprovalTemplate, Notification, Rule, SKU, now
from ..security import ROLES, db_session, permissions, require
from ..services.audit import log
from ..services import approval_objects as objects
from ..services import approval_gates as gates
from ..services import decision_duties
from ..approval_policy_models import ApprovalExecution

router=APIRouter(tags=['approvals'])

def ensure_workspace(db,tenant_id):
    # Called at onboarding/login and explicit writes; unique rule protects initialization.
    with db.no_autoflush:
        if not db.scalar(select(Rule).where(Rule.tenant_id==tenant_id,Rule.kind=='stock_low')):
            db.add(Rule(tenant_id=tenant_id,kind='stock_low',threshold=100))
        if not db.scalar(select(ApprovalTemplate).where(ApprovalTemplate.tenant_id==tenant_id)):
            db.add(ApprovalTemplate(tenant_id=tenant_id,name='Выпуск товара',roles=['finance','head']))
            db.add(ApprovalTemplate(tenant_id=tenant_id,name='Общее согласование',roles=['head']))
    try:db.commit()
    except IntegrityError:db.rollback()

class TemplateInput(BaseModel):
    name:str=Field(min_length=3,max_length=150)
    roles:list[str]=Field(min_length=1,max_length=8)
    mode:Literal['sequential','parallel']='sequential'

    @field_validator('name')
    @classmethod
    def clean_name(cls,value):
        if len(value.strip())<3:raise ValueError('Введите название маршрута')
        return value.strip()

    @field_validator('roles')
    @classmethod
    def check_roles(cls,values):
        if len(set(values))!=len(values) or any(v not in ROLES or v=='viewer' for v in values):
            raise ValueError('Укажите разные согласующие роли, кроме наблюдателя')
        return values

class TemplateUpdate(TemplateInput):
    version:int=Field(ge=1)

def template_dict(t):
    return {'id':t.id,'name':t.name,'roles':t.roles,'mode':t.mode,'version':t.version}

@router.get('/approval-templates')
def templates(user=Depends(require('approvals.read')),db=Depends(db_session)):
    return [template_dict(t) for t in db.scalars(select(ApprovalTemplate).where(ApprovalTemplate.tenant_id==user['tenant_id']))]

@router.post('/approval-templates',status_code=201)
def create_template(body:TemplateInput,user=Depends(require('approvals.configure')),db=Depends(db_session)):
    t=ApprovalTemplate(tenant_id=user['tenant_id'],**body.model_dump())
    db.add(t)
    try:db.flush()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Название маршрута уже используется')
    log(db,user,'approval.route_created',{'id':t.id,'name':t.name,'roles':t.roles,'mode':t.mode})
    db.commit()
    return template_dict(t)

@router.put('/approval-templates/{template_id}')
def update_template(template_id:str,body:TemplateUpdate,user=Depends(require('approvals.configure')),db=Depends(db_session)):
    t=db.scalar(select(ApprovalTemplate).where(ApprovalTemplate.id==template_id,ApprovalTemplate.tenant_id==user['tenant_id']).with_for_update())
    if not t:raise HTTPException(404)
    if t.version!=body.version:raise HTTPException(409,'Маршрут уже изменился')
    claimed=db.execute(update(ApprovalTemplate).where(ApprovalTemplate.id==t.id,ApprovalTemplate.tenant_id==user['tenant_id'],ApprovalTemplate.version==body.version).values(version=ApprovalTemplate.version+1),execution_options={'synchronize_session':False})
    if not claimed.rowcount:raise HTTPException(409,'Маршрут уже изменился')
    db.refresh(t)
    t.name,t.roles,t.mode=body.name,body.roles,body.mode
    log(db,user,'approval.route_updated',{'id':t.id,'version':t.version,'roles':t.roles,'mode':t.mode})
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Название маршрута уже используется')
    return template_dict(t)

def is_visible(approval,user,db=None):
    if approval.object_type=='expense_request':
        from ..services.expense_requests import can_read_approval
        if not can_read_approval(db,user,approval):return False
    return objects.can_read(approval.object_type,user) and (approval.requester==user['id'] or bool(effective_roles(user) & (set(approval.route)|{'head','admin'})))

def pending_roles(a,decisions):
    if a.status!='pending':return []
    if a.mode=='parallel':
        decided={d.role for d in decisions}
        return [role for role in a.route if role not in decided]
    return a.route[a.current_step:a.current_step+1]

def approval_dict(a,user,db):
    decisions=db.scalars(select(ApprovalDecision).where(ApprovalDecision.tenant_id==a.tenant_id,ApprovalDecision.approval_id==a.id).order_by(ApprovalDecision.created_at,ApprovalDecision.step)).all()
    waiting=pending_roles(a,decisions)
    snapshot=objects.visible_snapshot(a,user,db)
    valid=objects.current(db,a)
    policy_current=a.object_type not in gates.GATED_KINDS or gates.binding_current(db,a)
    execution=db.scalar(select(ApprovalExecution).where(ApprovalExecution.tenant_id==a.tenant_id,ApprovalExecution.approval_id==a.id))
    effective='executed' if execution else 'invalidated' if (not valid or not policy_current) and a.status in {'pending','approved'} else a.status
    return {**{k:getattr(a,k) for k in ('id','title','description','requester','route','mode','current_step','status','version','object_type','object_id','object_version','created_at')},'snapshot':snapshot,'object_current':valid,'policy_current':policy_current,'execution':{'action':execution.action,'actor':execution.actor,'created_at':execution.created_at} if execution else None,'effective_status':effective,'execution_policy':'sku_activation' if a.object_type=='sku' else 'separate_domain_action','current_role':waiting[0] if a.mode=='sequential' and waiting else None,'pending_roles':waiting,'can_decide':not (a.requester==user['id'] and decision_duties.forbidden(db,a.tenant_id,a.object_type)) and 'approvals.decide' in permissions(user) and valid and policy_current and bool(set(waiting)&effective_roles(user)),'decisions':[{k:getattr(d,k) for k in ('step','role','actor','decision','comment','created_at')} for d in decisions]}

@router.get('/approvals')
def approvals(user=Depends(require('approvals.read')),db=Depends(db_session)):
    records=db.scalars(select(Approval).where(Approval.tenant_id==user['tenant_id']).order_by(Approval.created_at.desc())).all()
    return [approval_dict(a,user,db) for a in records if is_visible(a,user,db)]

class NewApproval(BaseModel):
    title:str=Field(min_length=3,max_length=200)
    description:str=Field(default='',max_length=4000)
    template_id:str
    object_type:str=Field(default='proposal',pattern=r'^(proposal|sku|idea|design_project|content_card|contract|purchase_order|packaging_label|price_change|advertising_change|expense_request)$')
    object_id:str|None=None
    object_version:int|None=None

    @field_validator('title')
    @classmethod
    def clean_title(cls,value):
        if len(value.strip())<3:raise ValueError('Введите название')
        return value.strip()

@router.post('/approvals',status_code=201)
def create_approval(body:NewApproval,user=Depends(require('approvals.create')),db=Depends(db_session)):
    template=db.scalar(select(ApprovalTemplate).where(ApprovalTemplate.id==body.template_id,ApprovalTemplate.tenant_id==user['tenant_id']))
    if not template:raise HTTPException(404,'Маршрут не найден')
    snapshot={}
    required=None
    route,mode=list(template.roles),template.mode
    if body.object_type!='proposal':
        row=objects.check_create(db,body.object_type,body.object_id,body.object_version,user)
        if body.object_type in gates.GATED_KINDS:
            required=gates.required_route(db,user['tenant_id'],body.object_type,row)
            if required['enabled']:route,mode=required['required_roles'],required['mode']
        incompatible=[role for role in route if not objects.can_read(body.object_type,{'roles':[role]})]
        if incompatible:raise HTTPException(422,'Роли маршрута без права чтения объекта: '+', '.join(incompatible))
        snapshot=objects.snapshot(body.object_type,row)
        previous=db.scalars(select(Approval).where(Approval.tenant_id==user['tenant_id'],Approval.object_type==body.object_type,Approval.object_id==body.object_id,Approval.status=='pending').with_for_update()).all()
        for stale in previous:
            if objects.current(db,stale,row) and (stale.object_type not in gates.GATED_KINDS or gates.binding_current(db,stale,row)):raise HTTPException(409,'Объект уже находится на согласовании')
            stale.status='invalidated'
            stale.version+=1
            for n in db.scalars(select(Notification).where(Notification.tenant_id==stale.tenant_id,Notification.kind=='approval.waiting',Notification.object_ref.in_([f'{stale.id}:{i}' for i in range(len(stale.route))]),Notification.resolved_at.is_(None))):n.resolved_at=now()
            log(db,user,'approval.invalidated',{'id':stale.id,'object_id':stale.object_id,'reason':'object_changed'})
        db.flush()
    else:
        if body.object_id or body.object_version:raise HTTPException(422,'У общего согласования нет связанного объекта')
    a=Approval(tenant_id=user['tenant_id'],**body.model_dump(),requester=user['id'],requester_roles=user['roles'],route=route,mode=mode,snapshot=snapshot)
    db.add(a)
    try:db.flush()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Объект уже находится на согласовании')
    if required is not None:gates.bind_approval(db,a,required)
    log(db,user,'approval.created',{'id':a.id,'title':a.title,'route':a.route,'mode':a.mode,'object_version':a.object_version})
    for step,role in enumerate(a.route if a.mode=='parallel' else a.route[:1]):
        db.add(Notification(tenant_id=a.tenant_id,kind='approval.waiting',object_ref=f'{a.id}:{step}',role=role,title=f'Требуется согласование: {a.title}'))
    db.commit()
    return approval_dict(a,user,db)

class DecisionInput(BaseModel):
    decision:str=Field(pattern=r'^(approve|reject|return)$')
    comment:str=Field(default='',max_length=2000)
    version:int=Field(ge=1)
    role:str|None=None

@router.post('/approvals/{approval_id}/decision')
def decide(approval_id:str,body:DecisionInput,user=Depends(require('approvals.decide')),db=Depends(db_session)):
    # Always lock SKU before approval, matching catalog invalidation lock order.
    initial=db.scalar(select(Approval).where(Approval.id==approval_id,Approval.tenant_id==user['tenant_id']))
    if not initial or not is_visible(initial,user,db):raise HTTPException(404)
    row=None
    if initial.object_type!='proposal':
        row=objects.object_row(db,initial.object_type,initial.object_id,user['tenant_id'],lock=True)
    sku=row if initial.object_type=='sku' else None
    a=db.scalar(select(Approval).where(Approval.id==approval_id,Approval.tenant_id==user['tenant_id']).with_for_update().execution_options(populate_existing=True))
    if a.version!=body.version or a.status!='pending':raise HTTPException(409,'Согласование уже изменилось')
    if not objects.current(db,a,row):raise HTTPException(409,'Объект изменился. Создайте новое согласование')
    if a.object_type in gates.GATED_KINDS and not gates.binding_current(db,a,row):raise HTTPException(409,'Правило согласования изменилось. Создайте новое согласование')
    decisions=db.scalars(select(ApprovalDecision).where(ApprovalDecision.tenant_id==a.tenant_id,ApprovalDecision.approval_id==a.id)).all()
    waiting=pending_roles(a,decisions)
    eligible=[role for role in waiting if role in effective_roles(user)]
    if body.role is not None:
        if body.role not in eligible:raise HTTPException(403,'Роль не ожидается в маршруте или не назначена участнику')
        role=body.role
    elif not eligible:raise HTTPException(403,'Сейчас решение ожидается от другой роли')
    elif len(eligible)>1:raise HTTPException(422,'Выберите роль, от которой принимается решение')
    else:role=eligible[0]
    decision_duties.check(db,user,a.object_type,a.requester,body.comment,a.id)
    step=a.route.index(role)
    if body.decision in ('reject', 'return') and not body.comment.strip():raise HTTPException(422,'Укажите причину отклонения')
    claimed=db.execute(update(Approval).where(Approval.id==a.id,Approval.tenant_id==user['tenant_id'],Approval.version==body.version,Approval.status=='pending').values(version=Approval.version+1),execution_options={'synchronize_session':False})
    if not claimed.rowcount:raise HTTPException(409,'Другой участник уже принял решение')
    db.refresh(a)
    notification=db.scalar(select(Notification).where(Notification.tenant_id==a.tenant_id,Notification.kind=='approval.waiting',Notification.object_ref==f'{a.id}:{step}',Notification.role==role))
    if notification:notification.resolved_at=now()
    db.add(ApprovalDecision(tenant_id=user['tenant_id'],approval_id=a.id,step=step,role=role,actor=user['id'],decision=body.decision,comment=body.comment.strip()))
    if body.decision in ('reject', 'return'):a.status='returned' if body.decision=='return' else 'rejected'
    else:
        a.current_step+=1
        if a.current_step==len(a.route):
            a.status='approved'
            if sku:
                if not user.get('demo'):
                    from ..workspace_models import ProductLink, ProductPolicy
                    from ..services.operations import sku_required_systems
                    linked=set(db.scalars(select(ProductLink.system).where(ProductLink.tenant_id==sku.tenant_id,ProductLink.sku_id==sku.id,ProductLink.status=='confirmed')))
                    missing=sku_required_systems(sku)-linked
                    policy=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id==sku.tenant_id,ProductPolicy.sku_id==sku.id))
                    if missing or not sku.ean or not policy or policy.is_marked is None or policy.is_vet_controlled is None:
                        raise HTTPException(422,'Для активации нужны EAN, подтверждённые связи с 1С и площадками, классификация маркировки и ветконтроля')
                sku.status='active'
    if a.status=='pending' and a.mode=='sequential':
        db.add(Notification(tenant_id=a.tenant_id,kind='approval.waiting',object_ref=f'{a.id}:{a.current_step}',role=a.route[a.current_step],title=f'Требуется согласование: {a.title}'))
    if a.status!='pending':
        waiting_refs=[f'{a.id}:{i}' for i in range(len(a.route))]
        for unresolved in db.scalars(select(Notification).where(Notification.tenant_id==a.tenant_id,Notification.kind=='approval.waiting',Notification.object_ref.in_(waiting_refs),Notification.resolved_at.is_(None))):
            unresolved.resolved_at=now()
        for recipient in a.requester_roles[:1]:
            db.add(Notification(tenant_id=a.tenant_id,kind='approval.result',object_ref=a.id,role=recipient,subject=a.requester,title=f'{"Утверждено" if a.status=="approved" else "Возвращено на доработку" if a.status=="returned" else "Отклонено"}: {a.title}'))
    log(db,user,'approval.decision',{'id':a.id,'role':role,'mode':a.mode,'decision':body.decision,'comment':body.comment.strip(),'status':a.status})
    db.commit()
    return approval_dict(a,user,db)


@router.get('/approval-objects/options')
def approval_options(user=Depends(require('approvals.create')),db=Depends(db_session)):
    result=[]
    for kind,(model,domain,label,fields) in objects.SPECS.items():
        if not objects.can_create(kind,user):continue
        rows=db.scalars(select(model).where(model.tenant_id==user['tenant_id']).order_by(model.created_at.desc())).all()
        result.append({'object_type':kind,'label':label,'objects':[{'id':row.id,'title':getattr(row,'title',getattr(row,'name',getattr(row,'note',''))) or row.id,'version':row.version,'status':row.status} for row in rows if row.status not in {'archived','cancelled','signed'}]})
    return result
