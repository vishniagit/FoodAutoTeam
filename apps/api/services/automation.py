from datetime import timedelta
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from ..models import Notification, Rule, SKU, Task, now
from .audit import log
from .task_transitions import change_status, record_created
from .sla import deadline_for_task, halfway_reached, utc
from .inventory import stock_summary

def run_rule(db, rule, user, instant=None, *, sku_ids=None, create_only=False):
    instant = instant or now()
    created = closed = 0
    if rule.enabled:
        query=select(SKU).where(SKU.tenant_id == rule.tenant_id)
        if sku_ids is not None:query=query.where(SKU.id.in_(sku_ids))
        for sku in db.scalars(query):
            task = db.scalar(select(Task).where(Task.tenant_id==rule.tenant_id, Task.object_ref==sku.id, Task.source=='stock_low', Task.status.not_in(['done','cancelled'])).with_for_update().execution_options(populate_existing=True))
            stock = stock_summary(db, rule.tenant_id, sku, today=utc(instant).date())
            if sku.status=='active' and stock['available'] < rule.threshold and not task:
                due, snapshot = deadline_for_task(db, rule.tenant_id, instant)
                task=Task(tenant_id=rule.tenant_id,title=f'Пополнить остаток: {sku.name}',role='buyer',priority='high',source='stock_low',object_ref=sku.id,due_at=due,sla_snapshot=snapshot,created_at=instant)
                db.add(task)
                record_created(db,task,mode="rule",source_kind="rule.stock_low",actor=user.get("id") or None,at=instant)
                created += 1
            elif not create_only and (sku.status != 'active' or (stock['consistent'] and stock['available'] >= rule.threshold)) and task:
                change_status(db,task,task.version,'done',mode='rule',source_kind='rule.stock_low',actor=user.get('id') or None,at=instant)
                closed += 1
        result={'created':created,'closed':closed,'external_writes':0}
        rule.last_run_at=instant
        rule.last_result=result
        log(db,user,'automation.executed',result)
    return {'created':created,'closed':closed,'external_writes':0}

def check_overdue(db, tenant_id, instant):
    created=0
    instant = utc(instant)
    tasks=db.scalars(select(Task).where(Task.tenant_id==tenant_id).with_for_update()).all()
    for task in tasks:
        closed = task.status in ('done','cancelled')
        overdue=not closed and task.due_at is not None and utc(task.due_at)<instant
        halfway = halfway_reached(task, instant)
        # Resolve obsolete roles and closed tasks without resurrecting old notices.
        previous = db.scalars(select(Notification).where(Notification.tenant_id==tenant_id,
            Notification.object_ref==task.id, Notification.kind.in_(['task.halfway','task.overdue','task.escalation']))).all()
        for notification in previous:
            current_role = 'head' if notification.kind=='task.escalation' else task.role
            if not notification.resolved_at and (closed or notification.role != current_role):
                notification.resolved_at=instant
        half=db.scalar(select(Notification).where(Notification.tenant_id==tenant_id,
            Notification.kind=='task.halfway',Notification.object_ref==task.id,Notification.role==task.role))
        if halfway and not half:
            db.add(Notification(tenant_id=tenant_id,kind='task.halfway',object_ref=task.id,
                role=task.role,title=f'Половина срока задачи: {task.title}',created_at=instant))
            created+=1
        for kind,role in [('task.overdue',task.role),('task.escalation','head')]:
            notification=db.scalar(select(Notification).where(Notification.tenant_id==tenant_id,Notification.kind==kind,Notification.object_ref==task.id,Notification.role==role))
            if overdue and not notification:
                db.add(Notification(tenant_id=tenant_id,kind=kind,object_ref=task.id,role=role,title=f'Просрочена задача: {task.title}',created_at=instant))
                created+=1
            elif not overdue and notification and not notification.resolved_at:
                notification.resolved_at=instant
    return created

def scheduler_tick(engine, instant=None):
    """Atomic schedule claim and domain changes in the same DB transaction.

    The compare-and-set UPDATE ensures only one worker runs each due rule.
    A rolled-back run leaves the rule due for retry, without lost work.
    """
    instant=instant or now()
    completed=alerts=0
    with Session(engine) as db:
        ids=db.scalars(select(Rule.id).where(Rule.enabled==True,Rule.schedule_minutes>0,Rule.next_run_at<=instant)).all()
        for rule_id in ids:
            # Serialize configuration and execution on the same existing Rule.
            # SQLite's write lease precedes config reads; PostgreSQL refreshes
            # cached ORM values only after acquiring the row lock.
            if db.get_bind().dialect.name=='sqlite':
                db.execute(update(Rule).where(False).values(updated_at=Rule.updated_at))
            rule=db.scalar(select(Rule).where(Rule.id==rule_id).with_for_update().execution_options(populate_existing=True))
            if rule is None or not rule.enabled or not rule.schedule_minutes or rule.next_run_at is None or utc(rule.next_run_at)>utc(instant):
                db.commit();continue
            claim=db.execute(update(Rule).where(Rule.id==rule_id,Rule.config_version==rule.config_version,Rule.enabled==True,Rule.schedule_minutes>0,Rule.next_run_at==rule.next_run_at,Rule.next_run_at<=instant).values(next_run_at=instant+timedelta(minutes=rule.schedule_minutes)),execution_options={'synchronize_session':False})
            if claim.rowcount:
                db.refresh(rule)
                run_rule(db,rule,{'id':'system:scheduler','tenant_id':rule.tenant_id},instant)
                completed+=1
            db.commit()
        tenants=set(db.scalars(select(Task.tenant_id).distinct()))
        for tenant in tenants:
            # Serialize notifications with the per-tenant rule, including manual runs.
            rule=db.scalar(select(Rule).where(Rule.tenant_id==tenant,Rule.kind=='stock_low').with_for_update())
            if rule:
                db.execute(update(Rule).where(Rule.id==rule.id).values(updated_at=instant))
            count=check_overdue(db,tenant,instant)
            if count:
                log(db,{'id':'system:scheduler','tenant_id':tenant},'sla.alerts_created',{'count':count})
            alerts+=count
            db.commit()
    return {'runs':completed,'alerts':alerts}
