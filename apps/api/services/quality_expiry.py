"""Internal calendar-date reminders; no public registry or legal validation."""
import hashlib,json
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Task,Notification,SKU,Audit,now
from ..workspace_models import QualityDocument,OutboxEvent
from ..quality_expiry_models import QualityExpiryPolicy,QualityExpiryMilestone
from .operations import exception_task,resolve_task
from .audit import log
from .task_transitions import change_status

THRESHOLDS=(60,30,7,0)
ROUTE_ROLES={'product_manager','logistician','head','admin'}
EVENT_TYPE='quality.expiry_milestone'


def policy(db,tenant,lock=False):
    query=select(QualityExpiryPolicy).where(QualityExpiryPolicy.tenant_id==tenant)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=db.scalar(query)
    return {'enabled':row.enabled if row else True,'routes':row.routes if row else {str(day):'product_manager' for day in THRESHOLDS},
        'version':row.version if row else 0,'basis':'manual_internal_calendar_dates','public_registry_checked':False,
        'route_change_policy':'future_milestones_only','disabled_policy':'new_alerts_paused_existing_tasks_retained'}


def validate_policy(config):
    if set(config['routes'])!={str(day) for day in THRESHOLDS} or any(role not in ROUTE_ROLES for role in config['routes'].values()):
        raise HTTPException(409,'Маршруты сроков требуют корректной настройки')


def snapshot(document):
    return {key:getattr(document,key) for key in ('id','sku_id','kind','number')}|{
        'valid_from':document.valid_from.isoformat(),'valid_until':document.valid_until.isoformat(),
        'file_ref_hash':hashlib.sha256(document.file_ref.encode()).hexdigest()}


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def threshold_for(days):return min((day for day in THRESHOLDS if days<=day),default=None)


def task_title(document,threshold):
    state='дата окончания' if threshold==0 else f'порог {threshold} дней'
    return f'Документ {document.number}: {state}, {document.valid_until.isoformat()}'[:200]


def active_task(db,tenant,document_id):
    return db.scalar(select(Task).where(Task.tenant_id==tenant,Task.source=='quality_doc_expiring',
        Task.object_ref==document_id,Task.status.not_in(['done','cancelled'])).with_for_update())


def source_review(db,document,source_hash):
    return next((row for row in db.scalars(select(Audit).where(Audit.tenant_id==document.tenant_id,
        Audit.action=='quality_expiry.source_change_reviewed').order_by(Audit.created_at.desc(),Audit.id.desc()))
        if row.detail.get('document_id')==document.id and row.detail.get('valid_until')==str(document.valid_until)
        and row.detail.get('source_hash')==source_hash),None)


def changed_source_state(db,document,source_hash):
    previous=db.scalar(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==document.tenant_id,
        QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until,
        QualityExpiryMilestone.mode=='triggered').order_by(QualityExpiryMilestone.threshold))
    changed=previous is not None and previous.source_hash!=source_hash
    return changed,source_review(db,document,source_hash) if changed else None


def review_source_change(db,user,document_id,body):
    request_hash=digest({'document_id':document_id,**body.model_dump(mode='json')})
    previous=next((row for row in db.scalars(select(Audit).where(Audit.tenant_id==user['tenant_id'],
        Audit.action=='quality_expiry.source_change_reviewed')) if row.detail.get('idempotency_key')==body.idempotency_key),None)
    if previous:
        if previous.detail.get('request_hash')!=request_hash:raise HTTPException(409,'Ключ уже использован для другой проверки источника')
        return {'review_id':previous.id,'duplicate':True,'task_resolved':bool(previous.detail.get('task_resolved')),'public_registry_checked':False}
    config=policy(db,user['tenant_id'],True)
    if config['version']!=body.policy_version:raise HTTPException(409,'Настройка сроков изменилась')
    document=db.scalar(select(QualityDocument).where(QualityDocument.tenant_id==user['tenant_id'],
        QualityDocument.id==document_id).with_for_update().execution_options(populate_existing=True))
    if document is None:raise HTTPException(404,'Документ не найден')
    source_hash=digest(snapshot(document));urgent=threshold_for((document.valid_until-now().date()).days)
    if document.valid_until!=body.expected_valid_until or source_hash!=body.expected_source_hash or urgent!=body.expected_threshold:
        raise HTTPException(409,'Источник или текущий порог изменился; обновите предпросмотр')
    milestone=db.scalar(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==user['tenant_id'],
        QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until,
        QualityExpiryMilestone.threshold==urgent,QualityExpiryMilestone.mode=='triggered'))
    if milestone is None:
        milestone=db.scalar(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==user['tenant_id'],
            QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until,
            QualityExpiryMilestone.mode=='triggered').order_by(QualityExpiryMilestone.threshold))
    if milestone is None or milestone.source_hash==source_hash:raise HTTPException(422,'Нет изменившегося доказательства для текущего порога')
    task=db.scalar(select(Task).where(Task.tenant_id==user['tenant_id'],Task.id==milestone.task_id,
        Task.source=='quality_doc_expiring',Task.object_ref==document.id).with_for_update().execution_options(populate_existing=True))
    fresh_task_proof=db.scalar(select(QualityExpiryMilestone.id).where(QualityExpiryMilestone.tenant_id==user['tenant_id'],
        QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.source_hash==source_hash,
        QualityExpiryMilestone.task_id==task.id)) if task else None
    resolved=bool(task and milestone.threshold==urgent and task.status not in ['done','cancelled'] and not fresh_task_proof)
    if resolved:change_status(db,task,task.version,'done',mode='domain_condition',source_kind='quality_expiry.source_review',actor=user.get('id') or None)
    old_ids=list(db.scalars(select(QualityExpiryMilestone.id).where(QualityExpiryMilestone.tenant_id==user['tenant_id'],
        QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until,
        QualityExpiryMilestone.source_hash!=source_hash)))
    for identity in old_ids:
        for notification in db.scalars(select(Notification).where(Notification.tenant_id==user['tenant_id'],
            Notification.kind=='quality.expiry',Notification.object_ref=='quality-expiry:'+identity,Notification.resolved_at.is_(None))):
            notification.resolved_at=now()
    log(db,user,'quality_expiry.source_change_reviewed',{'idempotency_key':body.idempotency_key,'request_hash':request_hash,
        'document_id':document.id,'valid_until':str(document.valid_until),'threshold':urgent,'source_hash':source_hash,
        'previous_source_hash':milestone.source_hash,'reason_hash':hashlib.sha256(body.reason.encode()).hexdigest(),
        'task_id':task.id if task else None,'task_resolved':resolved,'public_registry_checked':False})
    db.flush()
    proof=source_review(db,document,source_hash)
    return {'review_id':proof.id,'duplicate':False,'task_resolved':resolved,'public_registry_checked':False}


def pending_event_current(db,event,milestone,document,config,today):
    if not config['enabled'] or milestone.mode!='triggered' or milestone.route_role not in ROUTE_ROLES:return False
    if document is None or document.valid_until!=milestone.valid_until or digest(snapshot(document))!=milestone.source_hash:return False
    if threshold_for((document.valid_until-today).days)!=milestone.threshold:return False
    task=db.scalar(select(Task).where(Task.tenant_id==event.tenant_id,Task.id==milestone.task_id,
        Task.source=='quality_doc_expiring',Task.object_ref==milestone.document_id))
    return bool(task and task.status not in ['done','cancelled'] and task.role==milestone.route_role)


def handler_quality_expiry_event(db,event,today=None):
    today=today or now().date()
    if event.event_type!=EVENT_TYPE:raise ValueError('Неверный тип события срока качества')
    milestone=db.scalar(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==event.tenant_id,
        QualityExpiryMilestone.id==event.payload.get('milestone_id'),QualityExpiryMilestone.event_id==event.id))
    if milestone is None:raise ValueError('Отсутствует подтверждение срабатывания порога')
    expected={'milestone_id':milestone.id,'document_id':milestone.document_id,'valid_until':str(milestone.valid_until),
        'threshold':milestone.threshold,'source_hash':milestone.source_hash}
    if event.payload!=expected:raise ValueError('Событие не соответствует сохранённому доказательству')
    document=db.scalar(select(QualityDocument).where(QualityDocument.tenant_id==event.tenant_id,QualityDocument.id==milestone.document_id))
    config=policy(db,event.tenant_id);validate_policy(config)
    if not pending_event_current(db,event,milestone,document,config,today):return {'notified':False,'obsolete':True}
    reference='quality-expiry:'+milestone.id
    existing=db.scalar(select(Notification).where(Notification.tenant_id==event.tenant_id,
        Notification.kind=='quality.expiry',Notification.object_ref==reference,Notification.role==milestone.route_role))
    if existing:return {'notified':False,'duplicate':True}
    db.add(Notification(tenant_id=event.tenant_id,kind='quality.expiry',object_ref=reference,
        role=milestone.route_role,title=task_title(document,milestone.threshold)))
    return {'notified':True,'external_channel_called':False}


def resolve_old_notifications(db,document):
    ids=list(db.scalars(select(QualityExpiryMilestone.id).where(QualityExpiryMilestone.tenant_id==document.tenant_id,
        QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until!=document.valid_until)))
    for identity in ids:
        for notification in db.scalars(select(Notification).where(Notification.tenant_id==document.tenant_id,
            Notification.kind=='quality.expiry',Notification.object_ref=='quality-expiry:'+identity,Notification.resolved_at.is_(None))):
            notification.resolved_at=now()


def resolve_old_evidence(db,document,today):
    task=active_task(db,document.tenant_id,document.id)
    resolved=bool(task)
    if task:resolve_task(db,document.tenant_id,'quality_doc_expiring',document.id)
    resolve_old_notifications(db,document)
    return int(resolved)


def scan_quality_expiry(db,tenant=None,today=None,expected_policy_version=None):
    today=today or now().date();configs={};totals={'documents':0,'milestones':0,'triggered':0,'backlog_skipped':0,'tasks_created':0,'tasks_escalated':0,'resolved':0,'events_created':0,'disabled':0,'invalid_sources':0,'blocked_sources':0}
    if tenant is None:
        # Discover without row locks, then use the same policy -> document lock
        # order as tenant scans and manual reviews. The caller commits once.
        tenants=list(db.scalars(select(QualityDocument.tenant_id).distinct().order_by(QualityDocument.tenant_id)))
        for selected in tenants:
            result=scan_quality_expiry(db,selected,today)
            for key in totals:totals[key]+=result[key]
        return {**totals,'as_of':str(today),'basis':'internal_calendar_dates','external_channels_called':False,'public_registry_checked':False}
    query=select(QualityDocument).order_by(QualityDocument.tenant_id,QualityDocument.id).with_for_update()
    if tenant is not None:query=query.where(QualityDocument.tenant_id==tenant)
    if tenant is not None:
        configs[tenant]=policy(db,tenant,True);validate_policy(configs[tenant])
        if expected_policy_version is not None and configs[tenant]['version']!=expected_policy_version:raise HTTPException(409,'Настройка сроков изменилась')
    for document in db.scalars(query):
        totals['documents']+=1
        if document.tenant_id not in configs:
            configs[document.tenant_id]=policy(db,document.tenant_id,True);validate_policy(configs[document.tenant_id])
        config=configs[document.tenant_id]
        sku=db.scalar(select(SKU.id).where(SKU.tenant_id==document.tenant_id,SKU.id==document.sku_id))
        if sku is None or document.valid_until<document.valid_from:
            totals['invalid_sources']+=1;continue
        days=(document.valid_until-today).days;urgent=threshold_for(days)
        task=active_task(db,document.tenant_id,document.id)
        if task:
            old=db.scalar(select(QualityExpiryMilestone.id).where(QualityExpiryMilestone.tenant_id==document.tenant_id,
                QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until!=document.valid_until,
                QualityExpiryMilestone.task_id==task.id))
            current=db.scalar(select(QualityExpiryMilestone.id).where(QualityExpiryMilestone.tenant_id==document.tenant_id,
                QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until,
                QualityExpiryMilestone.task_id==task.id))
            if old and not current:
                totals['resolved']+=resolve_old_evidence(db,document,today)
        resolve_old_notifications(db,document)
        if urgent is None:
            totals['resolved']+=resolve_old_evidence(db,document,today);continue
        if not config['enabled']:
            totals['disabled']+=1;continue
        source=snapshot(document);source_hash=digest(source)
        changed,reviewed=changed_source_state(db,document,source_hash)
        if changed and not reviewed:
            totals['blocked_sources']+=1;continue
        for threshold in THRESHOLDS:
            if days>threshold:continue
            existing=db.scalar(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==document.tenant_id,
                QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until,
                QualityExpiryMilestone.threshold==threshold))
            if existing:continue
            actionable=threshold==urgent;role=config['routes'][str(threshold)]
            milestone=QualityExpiryMilestone(id=str(uuid4()),tenant_id=document.tenant_id,document_id=document.id,valid_until=document.valid_until,
                threshold=threshold,route_role=role,policy_version=config['version'],source_hash=source_hash,
                evidence={'source':source,'observed_on':str(today),'days_remaining':days,'threshold':threshold,
                    'decision':'triggered' if actionable else 'backlog_skipped','public_registry_checked':False},
                mode='triggered' if actionable else 'backlog_skipped')
            totals['milestones']+=1
            if not actionable:
                db.add(milestone);db.flush();totals['backlog_skipped']+=1;continue
            task=active_task(db,document.tenant_id,document.id)
            if task is None:
                task=exception_task(db,document.tenant_id,'quality_doc_expiring',document.id,task_title(document,threshold),role)
                db.flush();totals['tasks_created']+=1
            else:
                if task.role!=role:task.role=role;task.assignee_id=None
                task.title=task_title(document,threshold);task.priority='high';task.version+=1
                totals['tasks_escalated']+=1
            milestone.task_id=task.id
            event=OutboxEvent(id=str(uuid4()),tenant_id=document.tenant_id,event_type=EVENT_TYPE,payload={'milestone_id':milestone.id,
                'document_id':document.id,'valid_until':str(document.valid_until),'threshold':threshold,'source_hash':source_hash})
            milestone.event_id=event.id;db.add_all([event,milestone]);db.flush()
            totals['triggered']+=1;totals['events_created']+=1
    return {**totals,'as_of':str(today),'basis':'internal_calendar_dates','external_channels_called':False,'public_registry_checked':False}


def preview(db,tenant,limit=200,today=None):
    today=today or now().date();config=policy(db,tenant);validate_policy(config)
    documents=list(db.scalars(select(QualityDocument).where(QualityDocument.tenant_id==tenant)
        .order_by(QualityDocument.valid_until,QualityDocument.id).limit(limit+1)))
    rows=[]
    for document in documents[:limit]:
        days=(document.valid_until-today).days;threshold=threshold_for(days)
        milestones=list(db.scalars(select(QualityExpiryMilestone).where(QualityExpiryMilestone.tenant_id==tenant,
            QualityExpiryMilestone.document_id==document.id,QualityExpiryMilestone.valid_until==document.valid_until)))
        recorded=next((row for row in milestones if row.threshold==threshold),None)
        source_hash=digest(snapshot(document));source_changed,reviewed=changed_source_state(db,document,source_hash)
        sku=db.scalar(select(SKU.id).where(SKU.tenant_id==tenant,SKU.id==document.sku_id))
        state='expired' if days<0 else 'expires_today' if days==0 else 'due' if threshold is not None else 'future'
        if source_changed:state='source_changed_reviewed' if reviewed else 'source_changed_requires_review'
        rows.append({'id':document.id,'sku_id':document.sku_id,'number':document.number,'kind':document.kind,
            'valid_from':document.valid_from,'valid_until':document.valid_until,'days_remaining':days,
            'state':state,'source_changed':source_changed,'requires_review':source_changed and reviewed is None,
            'threshold':threshold,'route_role':config['routes'][str(threshold)] if threshold is not None else None,
            'source_hash':source_hash,'milestones_recorded':sorted(row.threshold for row in milestones),
            'action_pending':config['enabled'] and threshold is not None and recorded is None and (not source_changed or reviewed is not None) and sku is not None and document.valid_until>=document.valid_from,
            'invalid_source':sku is None or document.valid_until<document.valid_from,
            'task_id':recorded.task_id if recorded else None})
    return {'policy':config,'as_of':str(today),'documents':rows,'has_more':len(documents)>limit,
        'read_only':True,'public_registry_checked':False,'external_channels_connected':False,
        'renewal_policy':'observed_source_date_changes_only_no_document_edit_endpoint'}
