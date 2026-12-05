"""Personal receipts over role notifications, with object ACL before projection.

The inbox never changes the legacy role read marker or business resolution.
SQL predicates are shared by pagination, bulk receipts and the full count.
"""
from ..security import effective_roles
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import String, and_, cast, exists, false, func, or_, select
from sqlalchemy.orm import load_only

from ..marketing_models import MarketingPlacement
from .marketing_links import today as marketing_today
from .committee_meetings import NOTICE_KINDS as COMMITTEE_KINDS
from ..models import Approval, Notification as Notice, NotificationRead as Receipt, SKU, Task, now
from ..security import ROLES, permissions
from ..workspace_models import Employee, ImportBatch, OutboxEvent, PurchaseOrder, QualityDocument, Review
from ..discovery_models import DiscoverySearch
from ..digest_models import DigestDelivery
from ..forecast_quality_models import ForecastQualityEvidence
from ..quality_expiry_models import QualityExpiryMilestone
from ..ai_models import AIBudget, AIBudgetAlert
from ..ai_job_models import AIJob
from .supplier_offer_contracts import AI_TASKS as SUPPLIER_OFFER_TASKS
from . import approval_objects
from .access_scope_guard import context_for_actor
from .audit import log
from .catalog_code_reservation import writer_lease
from .pagination import Cursor, CursorError, decode, encode, fingerprint, utc
from .task_visibility import task_predicates
from .system_health import NOTICE_KIND, SYSTEM_LINK

Category=Literal['all','tasks','approvals','events']
State=Literal['unread','all']
TASK_KINDS=('task.mention','task.unblocked','task.halfway','task.overdue','task.escalation','task.discussion','task.assigned','task.approval_waiting','task.approval_result')
APPROVAL_KINDS=('approval.waiting','approval.result','approval.discussion')
INTEGRATION_TITLES={
    'integration.onec_stock_stale': 'Склад фулфилмента: остатки по API устарели',
    'integration.key_issued': 'Склад фулфилмента: выпущен новый ключ',
    'integration.key_revoked': 'Склад фулфилмента: ключ отозван',
}
INTEGRATION_KINDS=tuple(INTEGRATION_TITLES)
LAUNCH_KINDS=('committee.launch_review_due',)
WEBHOOK_KIND='webhook.disabled'
OTHER_KINDS=('ai.job','table.refresh_failed','discovery.completed','quality.expiry','digest.daily','digest.weekly','forecast.quality.weekly','ai.budget80','event','marketing.tomorrow','marketing.overdue','autopilot.decision_returned',NOTICE_KIND,WEBHOOK_KIND)+INTEGRATION_KINDS+COMMITTEE_KINDS+LAUNCH_KINDS
SUPPORTED_KINDS=TASK_KINDS+APPROVAL_KINDS+OTHER_KINDS
EVENTS={
    'payout.mismatch':('finance.read','Обнаружено расхождение выплаты','/finance','Проверить выплаты'),
    'finance.report_loaded':('finance.read','Финансовый отчёт загружен','/finance/pnl','Проверить P&L'),
    'supply.delayed':('procurement.read','Изменился срок поставки','/supply/orders','Открыть заказы'),
    'receipt.created':('procurement.read','Сохранён акт приёмки','/supply/orders','Открыть заказы'),
    'review.negative_received':('reviews.read','Получен негативный отзыв','/sales/reviews','Открыть отзывы'),
    'sku.created':('catalog.read','Создан товар в справочнике','/products','Открыть товар'),
}


class InboxItem(BaseModel):
    id:str
    kind:str
    category:Literal['tasks','approvals','events']
    title:str
    description:str|None
    object_label:str|None
    role:str
    role_label:str
    event_count:int
    unread:bool
    read_at:datetime|None
    resolved_at:datetime|None
    created_at:datetime
    last_event_at:datetime
    href:str|None
    action_label:str|None
    priority:Literal['normal','warning','critical']
    status_label:str|None
    due_at:datetime|None


class InboxPage(BaseModel):
    items:list[InboxItem]
    next_cursor:str|None
    has_more:bool
    as_of:datetime


class InboxSummary(BaseModel):
    unread_count:int


class SeenInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str=Field(min_length=1,max_length=128)
    seen_event_count:int=Field(ge=1,le=2147483647,strict=True)


class ReadInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    items:list[SeenInput]=Field(min_length=1,max_length=100)

    @model_validator(mode='after')
    def unique(self):
        if len({item.id for item in self.items})!=len(self.items):raise ValueError('Уведомление повторяется в списке')
        return self


class ReadResult(InboxSummary):
    ok:Literal[True]=True


def access(user):
    context=context_for_actor(user)
    if 'notifications.read' not in permissions(user) or context.blocked or context.brands.mode!='all' or context.categories.mode!='all':
        raise HTTPException(403,'Нет доступа к общей панели уведомлений')
    return context


def source_exists(model,user,identity,*conditions):
    return exists(select(model.id).where(model.tenant_id==user['tenant_id'],model.id==identity,*conditions))


def approval_identity():
    # IDs need not be UUIDs; the producer adds exactly one numeric route step.
    return or_(Notice.object_ref==Approval.id,
        *(Notice.object_ref==Approval.id+':'+str(step) for step in range(8)))


def visible_predicate(user):
    grants=permissions(user);allowed=[]
    if 'system_health.read' in grants and effective_roles(user) & {'head', 'admin'}:
        allowed.append(Notice.kind == NOTICE_KIND)
    if 'team.write' in grants and effective_roles(user) & {'head', 'admin'}:
        allowed.append(Notice.kind == WEBHOOK_KIND)
    if 'integrations.read' in grants:
        allowed.append(Notice.kind.in_(INTEGRATION_KINDS))
    if {'autopilot.read', 'mp_actions.read'} <= grants:
        from ..mp_action_models import MPAction
        from .mp_actions import visible
        action_exists = exists(select(MPAction.id).where(visible(user),
            func.substr(Notice.object_ref, 1, func.length(MPAction.id) + 1) == MPAction.id + ':'))
        allowed.append(and_(Notice.kind == 'autopilot.decision_returned', Notice.subject == user['id'], action_exists))
    if 'tasks.read' in grants:
        allowed.append(and_(Notice.kind.in_(TASK_KINDS),exists(select(Task.id).where(*task_predicates(user),Task.id==Notice.object_ref))))
    if 'approvals.read' in grants:
        kinds=[Approval.object_type=='proposal']
        for kind,(model,domain,_,_) in approval_objects.SPECS.items():
            if domain+'.read' in grants:
                conditions=[model.status.not_in(['archived','cancelled'])] if hasattr(model,'status') else []
                if kind=='expense_request':
                    from .expense_requests import visible_expense_predicate
                    conditions.append(visible_expense_predicate(user,model))
                kinds.append(and_(Approval.object_type==kind,source_exists(model,user,Approval.object_id,*conditions)))
        ownership=Approval.requester==user['id']
        if effective_roles(user)&{'head','admin'}:ownership=True
        else:ownership=or_(ownership,*(cast(Approval.route,String).contains('"'+role+'"') for role in user['roles']))
        allowed.append(and_(Notice.kind.in_(APPROVAL_KINDS),exists(select(Approval.id).where(
            Approval.tenant_id==user['tenant_id'],approval_identity(),ownership,or_(*kinds)))))
    if 'committee.read' in grants:
        allowed.append(and_(Notice.kind.in_(COMMITTEE_KINDS + LAUNCH_KINDS), Notice.subject == user['id']))
    if 'marketing.read' in grants:
        day = marketing_today()
        allowed.append(and_(Notice.kind.in_(('marketing.tomorrow', 'marketing.overdue')), Notice.subject == user['id'],
            source_exists(MarketingPlacement, user, Notice.object_ref, MarketingPlacement.published_at.is_(None),
                or_(and_(Notice.kind == 'marketing.tomorrow', MarketingPlacement.planned_on == day + timedelta(days=1),
                        MarketingPlacement.status.in_(('planned', 'agreed'))),
                    and_(Notice.kind == 'marketing.overdue', MarketingPlacement.planned_on < day,
                         MarketingPlacement.status == 'agreed')))))
    # A skipped daily refresh of an AI table: its owner, while the table exists.
    from ..ai_table_models import AITable
    allowed.append(and_(Notice.kind=='table.refresh_failed',Notice.subject==user['id'],
        source_exists(AITable,user,Notice.object_ref,AITable.deleted_at.is_(None))))
    # V25: a finished AI job belongs to its requester only.
    allowed.append(and_(Notice.kind=='ai.job',Notice.subject==user['id'],exists(select(AIJob.id).where(
        AIJob.tenant_id==user['tenant_id'],AIJob.id==Notice.object_ref,AIJob.requested_by==user['id'],
        True if 'supplier_research.manage' in grants else AIJob.task_code.not_in(SUPPLIER_OFFER_TASKS)))))
    if 'ideas.read' in grants:
        allowed.append(and_(Notice.kind=='discovery.completed',source_exists(DiscoverySearch,user,Notice.object_ref)))
    if 'compliance.read' in grants or 'tasks.read' in grants:
        quality_access=True if 'compliance.read' in grants else exists(select(Task.id).where(
            *task_predicates(user),Task.id==QualityExpiryMilestone.task_id))
        allowed.append(and_(Notice.kind=='quality.expiry',exists(select(QualityExpiryMilestone.id).join(QualityDocument,
            and_(QualityDocument.tenant_id==QualityExpiryMilestone.tenant_id,QualityDocument.id==QualityExpiryMilestone.document_id))
            .join(SKU,and_(SKU.tenant_id==QualityDocument.tenant_id,SKU.id==QualityDocument.sku_id)).where(
                QualityExpiryMilestone.tenant_id==user['tenant_id'],Notice.object_ref=='quality-expiry:'+QualityExpiryMilestone.id,
                SKU.status.not_in(('paused', 'archived')),quality_access))))
    allowed.append(and_(Notice.kind.in_(['digest.daily','digest.weekly']),exists(select(DigestDelivery.id).where(
        DigestDelivery.tenant_id==user['tenant_id'],DigestDelivery.id==Notice.object_ref,DigestDelivery.role==Notice.role,
        Notice.kind=='digest.'+DigestDelivery.frequency))))
    if 'procurement.read' in grants:
        allowed.append(and_(Notice.kind=='forecast.quality.weekly',exists(select(ForecastQualityEvidence.id).join(SKU,
            and_(SKU.tenant_id==ForecastQualityEvidence.tenant_id,SKU.id==ForecastQualityEvidence.sku_id)).where(
                ForecastQualityEvidence.tenant_id==user['tenant_id'],ForecastQualityEvidence.id==Notice.object_ref,SKU.status.not_in(('paused', 'archived'))))))
    own_budget=True if 'team.write' in grants else and_(AIBudget.scope=='user',AIBudget.scope_key==sha256(user['id'].encode()).hexdigest())
    allowed.append(and_(Notice.kind=='ai.budget80',exists(select(AIBudgetAlert.id).join(AIBudget,and_(
        AIBudget.tenant_id==AIBudgetAlert.tenant_id,AIBudget.scope==AIBudgetAlert.scope,AIBudget.scope_key==AIBudgetAlert.scope_key))
        .where(AIBudgetAlert.tenant_id==user['tenant_id'],Notice.object_ref==AIBudgetAlert.scope+':'+AIBudgetAlert.scope_key+':'+AIBudgetAlert.month,own_budget))))
    event_types=[]
    for event_type,(permission,*_) in EVENTS.items():
        if permission not in grants:continue
        condition=True
        if event_type=='finance.report_loaded':condition=source_exists(ImportBatch,user,OutboxEvent.payload['batch_id'].as_string())
        elif event_type in {'supply.delayed','receipt.created'}:
            condition=source_exists(PurchaseOrder,user,OutboxEvent.payload['order_id'].as_string(),PurchaseOrder.status!='cancelled')
        elif event_type=='review.negative_received':condition=source_exists(Review,user,OutboxEvent.payload['review_id'].as_string())
        elif event_type=='sku.created':condition=source_exists(SKU,user,OutboxEvent.payload['sku_id'].as_string(),SKU.status.not_in(('paused', 'archived')))
        event_types.append(and_(OutboxEvent.event_type==event_type,condition))
    if event_types:
        allowed.append(and_(Notice.kind=='event',exists(select(OutboxEvent.id).where(OutboxEvent.tenant_id==user['tenant_id'],
            func.substr(Notice.object_ref,66)==OutboxEvent.id,or_(*event_types)))))
    role=True if 'admin' in effective_roles(user) else Notice.role.in_(effective_roles(user))
    role=or_(Notice.subject==user['id'],and_(Notice.subject.is_(None),role))
    # Legacy result events also belong exclusively to the requester.
    allowed_result=or_(Notice.kind!='approval.result',exists(select(Approval.id).where(Approval.tenant_id==user['tenant_id'],Approval.id==Notice.object_ref,Approval.requester==user['id'])))
    role=and_(role,allowed_result,or_(Notice.kind!='task.assigned',Notice.subject==user['id']))
    return and_(Notice.tenant_id==user['tenant_id'],role,Notice.event_count>=1,or_(*allowed) if allowed else false())


def unresolved_predicate(user):
    obsolete_task=and_(Notice.kind.in_(tuple(kind for kind in TASK_KINDS if kind not in ('task.discussion', 'task.mention'))),source_exists(Task,user,Notice.object_ref,Task.status.in_(['done','cancelled'])))
    current_assignment=exists(select(Task.id).join(Employee,and_(Employee.tenant_id==Task.tenant_id,Employee.id==Task.assignee_id)).where(
        Task.tenant_id==user['tenant_id'],Task.id==Notice.object_ref,Employee.subject==user['id'],Employee.active.is_(True)))
    obsolete_assignment=and_(Notice.kind=='task.assigned',~current_assignment)
    obsolete_approval=and_(Notice.kind=='approval.waiting',exists(select(Approval.id).where(
        Approval.tenant_id==user['tenant_id'],approval_identity(),Approval.status!='pending')))
    return and_(Notice.resolved_at.is_(None),~obsolete_task,~obsolete_approval,~obsolete_assignment)


def query(user):
    return select(Notice,Receipt.seen_event_count,Receipt.read_at).outerjoin(Receipt,and_(Receipt.tenant_id==Notice.tenant_id,
        Receipt.notification_id==Notice.id,Receipt.subject==user['id'])).where(visible_predicate(user))


def unread_predicate(user):
    return and_(unresolved_predicate(user),func.coalesce(Receipt.seen_event_count,0)<Notice.event_count)


def summary(db,user):
    access(user)
    total=db.scalar(query(user).where(unread_predicate(user),Notice.last_event_at<=now())
        .with_only_columns(func.count(Notice.id)).order_by(None))
    return {'unread_count':total or 0}


def batch(db,model,user,ids,fields=None,conditions=()):
    if not ids:return {}
    statement=select(model).where(model.tenant_id==user['tenant_id'],model.id.in_(ids),*conditions)
    if fields:statement=statement.options(load_only(*(getattr(model,field) for field in fields)))
    return {row.id:row for row in db.scalars(statement)}


def contexts(db,user,rows):
    notices=[row[0] for row in rows]
    tasks=batch(db,Task,user,{n.object_ref for n in notices if n.kind in TASK_KINDS},conditions=task_predicates(user))
    approval_ids={n.object_ref.rsplit(':',1)[0] if n.kind=='approval.waiting' else n.object_ref for n in notices if n.kind in APPROVAL_KINDS}
    approvals=batch(db,Approval,user,approval_ids,('id','title','status','current_step','route','mode','requester','object_type'))
    approvals={identity:row for identity,row in approvals.items() if approval_objects.can_read(row.object_type,user) and (
        row.requester==user['id'] or effective_roles(user)&(set(row.route)|{'head','admin'}))}
    searches=batch(db,DiscoverySearch,user,{n.object_ref for n in notices if n.kind=='discovery.completed'},('id','brief','status','progress'))
    events=batch(db,OutboxEvent,user,{n.object_ref[65:] for n in notices if n.kind=='event'},('id','event_type','payload'))
    milestones=batch(db,QualityExpiryMilestone,user,{n.object_ref.removeprefix('quality-expiry:') for n in notices if n.kind=='quality.expiry'},
        ('id','document_id','task_id','threshold'))
    if 'compliance.read' not in permissions(user):
        tasks.update(batch(db,Task,user,{m.task_id for m in milestones.values() if m.task_id},conditions=task_predicates(user)))
    docs=batch(db,QualityDocument,user,{m.document_id for m in milestones.values()},('id','number','valid_until'))
    evidence=batch(db,ForecastQualityEvidence,user,{n.object_ref for n in notices if n.kind=='forecast.quality.weekly'},('id','sku_id','week_start'))
    assignees=batch(db,Employee,user,{tasks[n.object_ref].assignee_id for n in notices if n.kind=='task.assigned' and n.object_ref in tasks and tasks[n.object_ref].assignee_id},('id','subject','active'))
    return {'tasks':tasks,'assignees':assignees,'approvals':approvals,'searches':searches,'events':events,'milestones':milestones,'docs':docs,'evidence':evidence,'db':db,
        'ai_jobs':batch(db,AIJob,user,{n.object_ref for n in notices if n.kind=='ai.job'})}


def item(row,user,context):
    n,seen,read_at=row
    result={'id':n.id,'kind':n.kind,'category':'tasks' if n.kind in TASK_KINDS else 'approvals' if n.kind in APPROVAL_KINDS else 'events',
        'title':n.title,'description':None,'object_label':None,'role':n.role,'role_label':ROLES.get(n.role,n.role),
        'event_count':n.event_count,'unread':n.resolved_at is None and (seen or 0)<n.event_count,'read_at':utc(read_at) if read_at else None,
        'resolved_at':utc(n.resolved_at) if n.resolved_at else None,'created_at':utc(n.created_at),'last_event_at':utc(n.last_event_at),'href':None,'action_label':None,
        'priority':'normal','status_label':'Решено' if n.resolved_at else None,'due_at':None}
    if n.kind in ('task.mention', 'task.unblocked'): result['role_label'] = 'Личное'
    target=quote(n.object_ref,safe='')
    if n.kind in TASK_KINDS:
        task=context['tasks'].get(n.object_ref)
        if task is None:return None
        result.update(object_label=task.title,href='/tasks/'+target,action_label='Открыть задачу',due_at=utc(task.due_at) if task.due_at else None,
            status_label={'open':'Открыта','in_progress':'В работе','waiting':'Ожидает','done':'Выполнена','cancelled':'Отменена'}.get(task.status,task.status))
        if n.kind not in ('task.discussion', 'task.mention') and task.status in {'done','cancelled'}:result['unread']=False
        if n.kind=='task.assigned':
            person=context['assignees'].get(task.assignee_id)
            if not person or not person.active or person.subject!=user['id']:result['unread']=False
        result['description']='Новые сообщения в обсуждении задачи.' if n.kind=='task.discussion' else 'Проверьте состояние задачи и следующий шаг.'
        result['priority']='critical' if n.kind=='task.escalation' else 'warning' if n.kind=='task.overdue' or task.priority=='high' else 'normal'
    elif n.kind in APPROVAL_KINDS:
        identity=n.object_ref.rsplit(':',1)[0] if n.kind=='approval.waiting' else n.object_ref
        approval=context['approvals'].get(identity)
        if approval is None:return None
        result.update(object_label=approval.title,href='/tasks/approvals?id='+quote(identity,safe=''),action_label='Открыть согласование',
            status_label={'pending':'Ожидает решения','approved':'Утверждено','rejected':'Отклонено','invalidated':'Требует обновления'}.get(approval.status,approval.status),
            description='Откройте согласование, чтобы проверить объект и доступные действия.')
        if n.kind=='approval.waiting':
            result['priority']='warning'
            if approval.status!='pending':result['unread']=False
    elif n.kind=='discovery.completed':
        search=context['searches'].get(n.object_ref)
        if search is None:return None
        result.update(object_label=str(search.brief.get('query','Исследование'))[:200],description=search.progress,
            href='/products/discovery?research='+target,action_label='Открыть исследование',
            status_label={'completed':'Завершено','partial':'Нужно проверить источники','failed':'Поиск остановлен'}.get(search.status,search.status))
    elif n.kind=='event':
        event=context['events'].get(n.object_ref[65:])
        if event is None or event.event_type not in EVENTS or EVENTS[event.event_type][0] not in permissions(user):return None
        _,title,href,label=EVENTS[event.event_type]
        result.update(title=title,href=href,action_label=label,description='Откройте связанный раздел, чтобы проверить событие.')
        if event.event_type in {'payout.mismatch','supply.delayed','review.negative_received'}:result['priority']='warning'
        if event.event_type=='sku.created' and event.payload.get('sku_id'):result['href']='/products/'+quote(str(event.payload['sku_id']),safe='')
    elif n.kind=='quality.expiry':
        milestone=context['milestones'].get(n.object_ref.removeprefix('quality-expiry:'))
        if milestone is None:return None
        if 'compliance.read' in permissions(user):
            document=context['docs'].get(milestone.document_id)
            if document is None:return None
            result.update(object_label='Документ '+document.number,description='Срок действия: '+str(document.valid_until),
                href='/products/documents?doc='+quote(document.id,safe=''),action_label='Проверить документ',priority='warning')
        else:
            task=context['tasks'].get(milestone.task_id)
            if task is None:return None
            result.update(object_label=task.title,description='Проверьте задачу по сроку документа.',
                href='/tasks/'+quote(task.id,safe=''),action_label='Открыть задачу',priority='warning',due_at=utc(task.due_at) if task.due_at else None)
    elif n.kind.startswith('digest.'):
        result.update(title='Ежедневная сводка команды' if n.kind=='digest.daily' else 'Еженедельная сводка команды',
            description='Внутренняя сводка роли с доступными вам разделами.',href='/tools/team-digests',action_label='Открыть сводки')
    elif n.kind=='forecast.quality.weekly':
        evidence=context['evidence'].get(n.object_ref)
        if evidence is None:return None
        result.update(description='Недельный срез от '+str(evidence.week_start),href='/tools/forecast-quality',action_label='Проверить прогноз')
    elif n.kind in ('marketing.tomorrow', 'marketing.overdue'):
        result.update(href='/sales?tab=ads&marketing=placements&placement='+quote(n.object_ref,safe=''),
                      action_label='Открыть размещение', priority='warning' if n.kind.endswith('overdue') else 'normal')
    elif n.kind in LAUNCH_KINDS:
        from .committee_launch import href
        plan_id, _, milestone = n.object_ref.partition(':')
        result.update(role_label='Комитет', href=href(plan_id, milestone or None),
                      action_label='Открыть сверку')
    elif n.kind in COMMITTEE_KINDS:
        result.update(role_label='Комитет', href='/new-products?tab=committee&meeting='+target,
                      action_label='Открыть заседание', priority='warning' if n.kind == 'committee.vote_requested' else 'normal')
    elif n.kind=='ai.job':
        from .platform_jobs import inbox_item
        job = context['ai_jobs'].get(n.object_ref)
        if job and job.task_code in SUPPLIER_OFFER_TASKS and 'supplier_research.manage' not in permissions(user):
            return None
        return inbox_item(context['db'],user,n,result,job)
    elif n.kind == 'autopilot.decision_returned':
        identity = quote(n.object_ref.rsplit(':', 1)[0], safe='')
        result.update(role_label='Личное', href='/autopilot?tab=queue&action='+identity,
                      action_label='Открыть решение')
    elif n.kind == WEBHOOK_KIND:
        result.update(href='/settings?tab=external-access', action_label='Открыть вебхуки', priority='warning')
    elif n.kind == NOTICE_KIND:
        result.update(href=SYSTEM_LINK, action_label='Открыть состояние платформы',
                      priority='normal' if n.object_ref.endswith(':recovered') else 'warning')
    elif n.kind=='table.refresh_failed':
        result.update(role_label='Личное',href='/tables/'+quote(n.object_ref,safe=''),action_label='Открыть таблицу',priority='warning',
            description='Ежедневное обновление из источника пропущено. Причина — на плашке источника в таблице.')
    elif n.kind=='ai.budget80':
        result.update(href='/tools/ai-gateway',action_label='Проверить AI-бюджет',priority='warning',
            description='Проверьте использование месячного бюджета и действующие ограничения.')
    elif n.kind in INTEGRATION_KINDS:
        result.update(title=INTEGRATION_TITLES[n.kind],
            href='/supply?tab=warehouse' if 'catalog.read' in permissions(user) else '/settings/onec',
            action_label='Открыть склад фулфилмента',
            priority='warning' if n.kind == 'integration.onec_stock_stale' else 'normal')
    return result


def listing(db,user,state='unread',category='all',limit=25,cursor=None,*,delivery_filter=None):
    context=access(user)
    filters={'state':state,'category':category,'access_policy_hash':context.policy_hash,'inbox_acl':'1'}
    scope=fingerprint('notification-inbox',user['tenant_id'],user['id'],user['roles'],sorted(permissions(user)),filters)
    try:bookmark=decode(cursor,scope) if cursor else None
    except CursorError as error:raise HTTPException(422,str(error)) from None
    at=bookmark.as_of if bookmark else utc(now())
    statement=query(user).where(Notice.last_event_at<=at)
    if state=='unread':statement=statement.where(unread_predicate(user))
    if category!='all':
        kinds=TASK_KINDS if category=='tasks' else APPROVAL_KINDS if category=='approvals' else OTHER_KINDS
        statement=statement.where(Notice.kind.in_(kinds))
    if delivery_filter is not None:statement=statement.where(delivery_filter)
    if bookmark:statement=statement.where(or_(Notice.last_event_at<bookmark.created_at,
        and_(Notice.last_event_at==bookmark.created_at,Notice.id<bookmark.identity)))
    rows=list(db.execute(statement.order_by(Notice.last_event_at.desc(),Notice.id.desc()).limit(limit+1)))
    more=len(rows)>limit;rows=rows[:limit]
    next_cursor=encode(Cursor(utc(rows[-1][0].last_event_at),rows[-1][0].id,at,scope)) if more else None
    current=contexts(db,user,rows)
    values=[value for row in rows if (value:=item(row,user,current)) is not None]
    return {'items':values,'next_cursor':next_cursor,'has_more':more,'as_of':at}


def mark_read(db,user,body):
    access(user);writer_lease(db)
    wanted={value.id:value.seen_event_count for value in body.items}
    rows=list(db.scalars(select(Notice).where(visible_predicate(user),Notice.id.in_(wanted)).order_by(Notice.id).with_for_update()))
    if {row.id for row in rows}!=set(wanted):raise HTTPException(404,'Уведомление недоступно')
    if any(wanted[row.id]>row.event_count for row in rows):raise HTTPException(422,'Отметка относится к ещё не полученному событию')
    dialect=db.get_bind().dialect.name
    if dialect=='postgresql':from sqlalchemy.dialects.postgresql import insert
    elif dialect=='sqlite':from sqlalchemy.dialects.sqlite import insert
    else:raise HTTPException(503,'Личные отметки не поддерживаются этим хранилищем')
    instant=now()
    for row in rows:
        statement=insert(Receipt).values(id=str(uuid5(NAMESPACE_URL,'notification-read:'+user['tenant_id']+':'+user['id']+':'+row.id)),
            tenant_id=user['tenant_id'],subject=user['id'],notification_id=row.id,seen_event_count=wanted[row.id],read_at=instant,created_at=instant,updated_at=instant)
        db.execute(statement.on_conflict_do_update(index_elements=['tenant_id','subject','notification_id'],
            set_={'seen_event_count':statement.excluded.seen_event_count,'read_at':instant,'updated_at':instant},
            where=Receipt.seen_event_count<statement.excluded.seen_event_count))
    log(db,user,'notification.personal_read',{'ids':sorted(wanted),'count':len(wanted)})
    return {'ok':True,**summary(db,user)}
