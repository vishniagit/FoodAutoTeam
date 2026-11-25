"""P11 communication, editable templates and explicitly confirmed local P7 drafts."""
from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...security import require, db_session
from ...services import platform_feedback as view, ai_jobs
from ...ai_job_models import AIJob
from ...services.audit import log
from ...services.platform_ops_cache import cached
from ...domains.pnl import persist
from . import ops_schemas as s
from .ops_common import private_response
from .actions import Created

router = APIRouter(prefix='/feedback', tags=['platform-feedback'], dependencies=[Depends(private_response)])


@router.get('', response_model=s.FeedbackPage)
def feed(provider: s.Provider | None = None, kind: Literal['review', 'question'] | None = None,
         rating: int | None = Query(None, ge=1, le=5), product: str | None = Query(None, max_length=128),
         unanswered: bool | None = None, since: date | None = None, until: date | None = None,
         overdue: bool | None = None, cursor: str | None = Query(None, max_length=2048), limit: int = Query(50, ge=1, le=100),
         only_attention: bool = False,
         user=Depends(require('reviews.read')), db=Depends(db_session)):
    return view.listing(db, user, provider=provider, kind=kind, rating=rating, product=product,
        unanswered=unanswered, since=since, until=until, overdue=overdue, cursor=cursor, limit=limit,
        only_attention=only_attention, count_attention=True)


@router.get('/insights', response_model=s.FeedbackInsights)
def insights(days: int = Query(90, ge=1, le=365), period: str | None = Query(None, max_length=32),
             provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all', user=Depends(require('reviews.read')), db=Depends(db_session)):
    from ...services import platform_core
    window = platform_core.period(period, db, user) if period else None
    return cached(db, user, 'feedback-insights-a7', lambda: jsonable_encoder(view.insights(db, user, days,
        since=window.since if window else None, until=window.until if window else None, provider=provider)), days, period, provider)


@router.get('/templates', response_model=s.Templates)
def templates(user=Depends(require('reviews.read')), db=Depends(db_session)):
    return view.templates(db, user)


@router.post('/templates', response_model=s.Template, status_code=201)
def create_template(body: s.TemplateInput, user=Depends(require('reviews.write')), db=Depends(db_session)):
    return persist(db, lambda: view.save_template(db, user, body))


@router.put('/templates/{code}', response_model=s.Template)
def update_template(code: str, body: s.TemplateUpdate, user=Depends(require('reviews.write')), db=Depends(db_session)):
    return persist(db, lambda: view.save_template(db, user, body, code))


@router.delete('/templates/{code}', response_model=s.Deleted)
def delete_template(code: str, body: s.Version, user=Depends(require('reviews.write')), db=Depends(db_session)):
    return persist(db, lambda: view.delete_template(db, user, code, body.version))


@router.post('/send', response_model=Created, status_code=201)
def send(body: s.Send, user=Depends(require('reviews.write')), db=Depends(db_session)):
    return view.send(db, user, body)


@router.post('/{identity}/draft', response_model=s.DraftJob, status_code=202)
def draft(identity: str, body: s.DraftRequest, user=Depends(require('reviews.write')), db=Depends(db_session)):
    item = view.get(db, user, identity)
    task = 'review_reply' if item['kind'] == 'review' else 'question_answer'
    def enqueue():
        job = ai_jobs.enqueue(db, user, task, identity, 'feedback:' + ai_jobs.user_key(user['id'])[:16] + ':' + str(body.request_key))
        log(db, user, 'review.ai_draft_requested', {'job_id': job.id, 'subject_id': identity})
        db.commit()
        return jsonable_encoder(ai_jobs.present(job))
    return persist(db, enqueue)


class DraftBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(min_length=1, max_length=50)
    request_key: UUID


class DraftBatchResult(BaseModel):
    items: list[s.DraftJob]


@router.post('/drafts/batch', response_model=DraftBatchResult, status_code=202)
def draft_batch(body: DraftBatch, user=Depends(require('reviews.write')), db=Depends(db_session)):
    if len(set(body.ids)) != len(body.ids): raise HTTPException(422, 'Отзывы в пакете повторяются')
    result = []
    for identity in body.ids:
        item = view.get(db, user, identity)
        if item['answered']: raise HTTPException(409, 'В пакете есть отзыв или вопрос с ответом')
        task = 'review_reply' if item['kind'] == 'review' else 'question_answer'
        from hashlib import sha256
        key = 'feedback-batch:'+sha256((user['id']+str(body.request_key)+identity).encode()).hexdigest()
        job = ai_jobs.enqueue(db, user, task, identity, key)
        log(db, user, 'review.ai_draft_requested', {'job_id': job.id, 'subject_id': identity})
        result.append(ai_jobs.present(job))
    db.commit()
    return {'items': result}


@router.get('/drafts/{job_id}', response_model=s.DraftJob)
def draft_status(job_id: str, user=Depends(require('reviews.write')), db=Depends(db_session)):
    job = ai_jobs.visible(db, user, job_id)
    if job.task_code not in ('review_reply', 'question_answer'):
        raise HTTPException(404, 'Черновик ответа не найден')
    return ai_jobs.present(job)


@router.get('/{identity}/draft', response_model=s.LatestDraft)
def latest_draft(identity: str, user=Depends(require('reviews.write')), db=Depends(db_session)):
    view.get(db, user, identity)
    job = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.requested_by == user['id'],
        AIJob.subject_id == identity, AIJob.task_code.in_(('review_reply', 'question_answer')))
        .order_by(AIJob.created_at.desc(), AIJob.id).limit(1))
    return {'job': ai_jobs.present(ai_jobs.visible(db, user, job.id)) if job else None}
