"""AI drafts through the queue: settings per task, requests, status and decisions."""
from ..security import effective_roles
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from ..ai_job_models import AIJob
from ..ai_models import AIRouteConfig
from ..connectors import codex_cli
from ..models import now
from ..security import actor, db_session, permissions, require
from ..services import ai_jobs as service
from ..services.audit import log

router = APIRouter(prefix='/v2/ai', tags=['ai-jobs'])


def owner(user=Depends(require('team.write'))):
    if 'admin' not in effective_roles(user): raise HTTPException(403, 'Настройки ИИ доступны администратору')
    return user


@router.get('/status')
def status(response: Response, user=Depends(actor), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    allowed = permissions(user)
    since = now() - timedelta(days=1)
    used = db.scalar(select(func.count()).select_from(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.created_at >= since))
    tasks = []
    for task in service.TASKS.values():
        config = service.route(db, user['tenant_id'], task)
        from ..services.codex_runner import enabled as images_ready
        tasks.append({'code': task.code, 'label': task.label, 'enabled': images_ready() if task.code == 'card_images' else bool(config and config.enabled),
                      'version': config.version if config else 0, 'can_request': service.authorized(task, user)})
    return {'provider': 'codex', 'provider_ready': codex_cli.binary() is not None, 'daily_limit': service.daily_limit(),
            'used_today': used, 'configurable': 'admin' in effective_roles(user) and 'team.write' in allowed, 'tasks': tasks}


@router.get('/journal')
def journal(response: Response, user=Depends(owner), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.journal(db, user['tenant_id'])


class TaskSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    version: int = Field(ge=0, strict=True)


@router.put('/tasks/{task_code}')
def configure(task_code: str, body: TaskSettings, user=Depends(owner), db=Depends(db_session)):
    task = service.spec(task_code)
    if task.code == 'card_images':
        raise HTTPException(409, 'Изображения используют существующую конфигурацию раннера дизайна')
    if body.enabled and codex_cli.binary() is None: raise HTTPException(409, 'Codex не найден на сервере')
    row = service.route(db, user['tenant_id'], task)
    values = dict(provider='codex', model='codex', region='foreign', enabled=body.enabled, timeout_seconds=180, retries=1,
                  **service.ROUTE_DEFAULTS.get(task.code, {}))
    if row is None:
        if body.version != 0: raise HTTPException(409, 'Настройки изменились. Обновите страницу')
        row = AIRouteConfig(tenant_id=user['tenant_id'], task_code=task.code, data_class=task.data_class, version=1, **values); db.add(row)
    else:
        changed = db.execute(update(AIRouteConfig).where(AIRouteConfig.tenant_id == user['tenant_id'], AIRouteConfig.id == row.id,
                                                         AIRouteConfig.version == body.version)
                             .values(version=AIRouteConfig.version + 1, updated_at=now(), **values), execution_options={'synchronize_session': False})
        if not changed.rowcount: raise HTTPException(409, 'Настройки изменились. Обновите страницу')
    log(db, user, 'ai.task_configured', {'task_code': task.code, 'enabled': body.enabled})
    db.commit()
    return {'code': task.code, 'enabled': body.enabled}


class JobRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    task_code: str = Field(pattern=r'^[a-z][a-z0-9_]{1,59}$')
    subject_id: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=8, max_length=120)


@router.post('/jobs', status_code=202)
def request_job(body: JobRequest, user=Depends(actor), db=Depends(db_session)):
    job = service.enqueue(db, user, body.task_code, body.subject_id, body.idempotency_key)
    log(db, user, 'ai.job_requested', {'job_id': job.id, 'task_code': job.task_code, 'subject_id': job.subject_id})
    db.commit()
    return service.present(job)


@router.get('/jobs/latest')
def latest(task_code: str, subject_id: str, response: Response, user=Depends(actor), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    task = service.spec(task_code)
    if not service.authorized(task, user): raise HTTPException(403, 'Недостаточно прав')
    job = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.task_code == task_code, AIJob.subject_id == subject_id,
                                        *([AIJob.requested_by == user['id']] if task.personal else []))
                    .order_by(AIJob.created_at.desc()).limit(1))
    return {'job': service.present(service.visible(db, user, job.id)) if job else None}


@router.get('/jobs/{job_id}')
def job_status(job_id: str, response: Response, user=Depends(actor), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return service.present(service.visible(db, user, job_id))


class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['accepted', 'rejected']
    rating: int | None = Field(default=None, ge=-1, le=1, strict=True)


@router.post('/jobs/{job_id}/decision')
def decide(job_id: str, body: Decision, user=Depends(actor), db=Depends(db_session)):
    job = service.visible(db, user, job_id)
    service.decide(db, user, job, body.decision, body.rating)
    log(db, user, 'ai.job_decided', {'job_id': job.id, 'task_code': job.task_code, 'decision': body.decision, 'rating': body.rating})
    db.commit()
    return {'id': job.id, 'decision': body.decision}
