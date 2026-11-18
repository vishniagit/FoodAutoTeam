"""Release 12 AI facade. Drafts and human tasks only, never marketplace writes."""
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import select, func
from ...ai_job_models import AIJob
from ...ai_models import AIBudget, AIMonthLedger
from ...models import Audit
from ...security import actor, db_session, require
from ...services import ai_jobs, block_ai, price_advice, price_preview_v2
from ...services.audit import log
from .ops_common import private_response

router = APIRouter(tags=['platform-ai'], dependencies=[Depends(private_response)])
TaskCode = Literal['block_explain', 'anomaly_explain', 'article_suggest', 'price_advice', 'day_summary', 'weekly_comment', 'import_mapping']


class ContextResult(block_ai.Strict):
    id: str
    expires_at: datetime


class Request(block_ai.Strict):
    task_code: TaskCode
    subject_id: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=8, max_length=120)


class Job(block_ai.Strict):
    id: str
    task_code: str
    subject_id: str
    status: str
    result: dict | None
    error: str | None
    decision: str | None
    rating: int | None
    created_at: str
    finished_at: str | None


class Latest(block_ai.Strict):
    job: Job | None


class Availability(block_ai.Strict):
    enabled: bool
    available: bool
    reason: str | None


@router.get('/ai/availability', response_model=Availability)
def availability(task_code: TaskCode, user=Depends(actor), db=Depends(db_session)):
    from ...models import now
    from ...security import permissions
    from ...services.ai_gateway import scopes, user_key, units
    from datetime import timedelta
    task = ai_jobs.spec(task_code)
    if not ai_jobs.authorized(task, user): raise HTTPException(403, 'Нет права на ИИ-задачу')
    config = ai_jobs.route(db, user['tenant_id'], task)
    if config is None or not config.enabled:
        return {'enabled': False, 'available': False, 'reason': 'нет данных: ИИ-функция выключена в настройках ИИ'}
    for scope, key in scopes(task_code, user_key(user['id'])):
        budget = db.scalar(select(AIBudget).where(AIBudget.tenant_id == user['tenant_id'], AIBudget.scope == scope, AIBudget.scope_key == key))
        ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id == user['tenant_id'], AIMonthLedger.scope == scope,
            AIMonthLedger.scope_key == key, AIMonthLedger.month == now().strftime('%Y-%m')))
        spent = ledger.spent_units + ledger.reserved_units if ledger else 0
        if budget and spent + units(ai_jobs.ESTIMATE) > budget.monthly_limit_units:
            return {'enabled': True, 'available': False, 'reason': 'нет данных: месячный бюджет ИИ исчерпан. Обратитесь к администратору'}
    used = db.scalar(select(func.count()).select_from(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.created_at >= now()-timedelta(days=1)))
    if used >= ai_jobs.daily_limit():
        return {'enabled': True, 'available': False, 'reason': 'нет данных: достигнут суточный лимит ИИ. Попробуйте завтра'}
    return {'enabled': True, 'available': True, 'reason': None}


@router.post('/ai/block-context', response_model=ContextResult, status_code=201)
def block_context(body: block_ai.Context, user=Depends(require('reports.read')), db=Depends(db_session)):
    result = block_ai.save(db, user, body)
    db.commit()
    return result


@router.post('/ai/jobs', response_model=Job, status_code=202)
def request(body: Request, user=Depends(actor), db=Depends(db_session)):
    job = ai_jobs.enqueue(db, user, body.task_code, body.subject_id, body.idempotency_key)
    log(db, user, 'ai.job_requested', {'job_id': job.id, 'task_code': job.task_code})
    db.commit()
    return ai_jobs.present(job)


@router.get('/ai/jobs/latest', response_model=Latest)
def latest(task_code: TaskCode, subject_id: str = Query(max_length=200), user=Depends(actor), db=Depends(db_session)):
    task = ai_jobs.spec(task_code)
    from ...security import permissions
    if not ai_jobs.authorized(task, user): raise HTTPException(403, 'Нет права на ИИ-задачу')
    job = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.task_code == task_code,
        AIJob.subject_id == subject_id, *([AIJob.requested_by == user['id']] if task.personal else []))
        .order_by(AIJob.created_at.desc(), AIJob.id).limit(1))
    return {'job': ai_jobs.present(ai_jobs.visible(db, user, job.id)) if job else None}


@router.get('/ai/jobs/{job_id}', response_model=Job)
def status(job_id: str, user=Depends(actor), db=Depends(db_session)):
    return ai_jobs.present(ai_jobs.visible(db, user, job_id))


class Confirm(block_ai.Strict):
    confirmed: Literal[True]


class Applied(block_ai.Strict):
    task_id: str


@router.post('/ai/jobs/{job_id}/apply-price', response_model=Applied, status_code=201)
def apply_price(job_id: str, body: Confirm, user=Depends(require('catalog.write')), db=Depends(db_session)):
    price_advice.authorize(user)
    job = ai_jobs.visible(db, user, job_id)
    if job.task_code != 'price_advice': raise HTTPException(404, 'Рекомендация цены не найдена')
    if job.status != 'done' or job.decision == 'rejected': raise HTTPException(409, 'Рекомендация ещё не готова или отклонена')
    if job.decision == 'accepted':
        event = db.scalar(select(Audit).where(Audit.tenant_id == user['tenant_id'],
            Audit.action == 'ai.price_task_created', Audit.detail['job_id'].as_string() == job.id))
        if event: return {'task_id': event.detail['task_id']}
        raise HTTPException(409, 'По рекомендации уже принято решение')
    output = price_advice.Advice.model_validate(job.result)
    price_advice.validate(price_advice.source(db, user, job.subject_id), output)
    if output.action == 'keep': raise HTTPException(409, 'Текущую цену менять не требуется')
    ai_jobs.decide(db, user, job, 'accepted')
    task = price_preview_v2.change_task(db, user, job.subject_id, output.provider, output.price, output.why)
    log(db, user, 'ai.price_task_created', {'job_id': job.id, 'task_id': task.id})
    db.commit()
    return {'task_id': task.id}


