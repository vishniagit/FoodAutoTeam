"""Internal exception task hook. Caller owns reconciliation transaction.

The writer calls this before final immutable event snapshot construction and
includes returned task ID in that snapshot. No commits or external outbox.
"""
from datetime import date
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Task,now
from ..security import permissions
from .sla import deadline_for_task
from .task_transitions import record_created


def prepare_exception_task(db,user,event_id,action,expected=None):
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет доступа к записи исключения сверки')
    if action!='exception':return None
    try:
        if not isinstance(event_id,str) or str(UUID(event_id))!=event_id:raise ValueError
    except (ValueError,TypeError,AttributeError):raise HTTPException(422,'Некорректная ссылка факта сверки') from None
    tenant=user['tenant_id']
    previous=db.scalar(select(Task).where(Task.tenant_id==tenant,Task.source=='finance_payout_mismatch',
        Task.object_ref==event_id).with_for_update().execution_options(populate_existing=True))
    if previous:return previous
    at=now()
    try:deadline,snapshot=deadline_for_task(db,tenant,at)
    except ValueError as error:raise HTTPException(422,'Проверьте рабочий календарь: '+str(error)) from None
    title = 'Проверить выплату площадки, по которой внесли расхождение'
    if expected and expected.source_transaction_id and expected.channel in ('WB', 'Ozon'):
        provider, _, since = expected.source_transaction_id.partition(':')
        if provider == expected.channel.lower():
            try:
                from .payouts_v2 import period_of
                first, last = period_of(provider, date.fromisoformat(since))
                title = f'Проверить расхождение по выплате {expected.channel} за {first:%d.%m}–{last:%d.%m.%Y}'
            except ValueError:
                pass
    task=Task(tenant_id=tenant,source='finance_payout_mismatch',object_ref=event_id,
        title=title,role='finance',priority='high',
        due_at=deadline,sla_snapshot=snapshot)
    db.add(task)
    record_created(db,task,mode='domain_condition',source_kind='condition.finance_payout_mismatch',actor=user.get('id'),at=at)
    return task
