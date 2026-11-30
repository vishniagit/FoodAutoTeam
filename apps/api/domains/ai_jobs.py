"""AI drafts through the queue: settings per task, requests, status and decisions."""
from ..security import effective_roles
from datetime import timedelta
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


class TaskSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    version: int = Field(ge=0, strict=True)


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
