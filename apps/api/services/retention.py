"""Manual bounded retention of completed technical WorkerCycle records only."""
import hashlib
import json
from datetime import timedelta,timezone
from fastapi import HTTPException
from sqlalchemy import select,func,delete,update
from ..models import now
from ..queue_models import WorkerCycle
from ..retention_models import RetentionPolicy,RetentionPlan,RetentionExecution
from .audit import log

def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
def policy_dict(row):
    return {'enabled':row.enabled,'days':row.days,'batch_size':row.batch_size,'version':row.version} if row else {'enabled':False,'days':30,'batch_size':100,'version':0}
def conditions(tenant,cutoff):
    return (WorkerCycle.tenant_id==tenant,WorkerCycle.finished_at.is_not(None),WorkerCycle.finished_at<cutoff,WorkerCycle.status.in_(['succeeded','failed']))
def present(plan):
    return {'id':plan.id,'cutoff':utc(plan.cutoff).isoformat(),'policy_version':plan.policy_version,'eligible_count':plan.eligible_count,
        'selected_count':len(plan.selected_ids),'state':plan.state,'version':plan.version,'resource':'finished_worker_cycles','automatic_cleanup':False}
def execution_dict(row):
    return {'id':row.id,'plan_id':row.plan_id,'cutoff':utc(row.cutoff).isoformat(),'policy_version':row.policy_version,
        'deleted_count':row.deleted_count,'selected_count':row.selected_count,'resource':'finished_worker_cycles','automatic_cleanup':False}
def preview(db,tenant,instant=None):
    policy=db.scalar(select(RetentionPolicy).where(RetentionPolicy.tenant_id==tenant).with_for_update())
    config=policy_dict(policy);cutoff=utc(instant or now())-timedelta(days=config['days'])
    filters=conditions(tenant,cutoff)
    count=db.scalar(select(func.count()).select_from(WorkerCycle).where(*filters))
    ids=list(db.scalars(select(WorkerCycle.id).where(*filters).order_by(WorkerCycle.finished_at,WorkerCycle.id).limit(config['batch_size'])))
    row=RetentionPlan(tenant_id=tenant,policy_version=config['version'],cutoff=cutoff,selected_ids=ids,eligible_count=count)
    db.add(row);db.flush();return row

def execute(db,user,plan_id,version,policy_version,idempotency_key):
    tenant=user['tenant_id']
    fingerprint=hashlib.sha256(json.dumps({'plan_id':plan_id,'version':version,'policy_version':policy_version},sort_keys=True).encode()).hexdigest()
    # Same policy lock order as preview/config; serializes concurrent cleanup batches.
    policy=db.scalar(select(RetentionPolicy).where(RetentionPolicy.tenant_id==tenant).with_for_update().execution_options(populate_existing=True))
    previous=db.scalar(select(RetentionExecution).where(RetentionExecution.tenant_id==tenant,RetentionExecution.idempotency_key==idempotency_key))
    if previous:
        if previous.request_hash!=fingerprint:raise HTTPException(409,'Ключ уже использован для другого плана очистки')
        return previous
    plan=db.scalar(select(RetentionPlan).where(RetentionPlan.tenant_id==tenant,RetentionPlan.id==plan_id).with_for_update().execution_options(populate_existing=True))
    if plan is None:raise HTTPException(404,'План очистки не найден')
    if policy is None or not policy.enabled:raise HTTPException(422,'Ручная очистка выключена настройками')
    if policy.version!=policy_version or plan.policy_version!=policy_version:raise HTTPException(409,'Настройки изменились; создайте новый предпросмотр')
    if plan.state!='previewed' or plan.version!=version:raise HTTPException(409,'План очистки уже использован или изменился')
    if len(plan.selected_ids)>policy.batch_size or len(plan.selected_ids)>1000:raise HTTPException(409,'План превышает ограничение партии')
    changed=db.execute(update(RetentionPlan).where(RetentionPlan.id==plan.id,RetentionPlan.tenant_id==tenant,
        RetentionPlan.version==version,RetentionPlan.state=='previewed').values(state='executed',version=version+1),execution_options={'synchronize_session':False})
    if not changed.rowcount:raise HTTPException(409,'План уже использован')
    # Revalidate all eligibility predicates; never expand a frozen batch after preview.
    removed=db.execute(delete(WorkerCycle).where(*conditions(tenant,plan.cutoff),WorkerCycle.id.in_(plan.selected_ids)),execution_options={'synchronize_session':False})
    row=RetentionExecution(tenant_id=tenant,plan_id=plan.id,idempotency_key=idempotency_key,request_hash=fingerprint,cutoff=plan.cutoff,
        deleted_count=removed.rowcount,selected_count=len(plan.selected_ids),policy_version=policy_version)
    db.add(row);db.flush()
    log(db,user,'retention.worker_cycles_removed',{'deleted_count':row.deleted_count,'selected_count':row.selected_count,
        'cutoff':utc(plan.cutoff).isoformat(),'policy_version':policy_version,'resource':'finished_worker_cycles'})
    return row
