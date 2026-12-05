"""AI task settings and their audit and budget summaries."""
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from ..ai_models import AIBudget, AIGlobalSettings, AIMonthLedger, AIRouteConfig
from ..connectors import codex_cli
from ..local_account_models import LocalAccount
from ..models import Audit, now
from ..security import db_session, effective_roles, permissions, require
from ..services import ai_global, ai_jobs as service
from ..services.ai_gateway import amount
from ..services.audit import log
from ..workspace_models import Employee

router = APIRouter(prefix='/v2/ai', tags=['ai-jobs'])


class GlobalSettings(BaseModel):
    enabled: bool = True
    version: int = 0
    changed_by: str | None = None
    changed_at: datetime | None = None
    saved_task_codes: list[str] = Field(default_factory=list)


class TaskState(BaseModel):
    code: str
    label: str
    enabled: bool
    version: int
    can_request: bool
    changed_by: str | None
    changed_at: datetime | None
    monthly_budget: Decimal | None
    monthly_spent: Decimal
    managed_separately: bool


class TaskSettingsStatus(BaseModel):
    provider: str
    provider_ready: bool
    daily_limit: int
    used_today: int
    configurable: bool
    tasks: list[TaskState]
    active_task_count: int
    global_settings: GlobalSettings = Field(serialization_alias='global')


class TaskSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    version: int = Field(ge=0, strict=True)


def owner(user=Depends(require('team.write'))):
    if 'admin' not in effective_roles(user):
        raise HTTPException(403, 'Настройки ИИ доступны администратору')
    return user


def actor_names(db, tenant, subjects):
    if not subjects:
        return {}
    names = dict(db.execute(select(Employee.subject, Employee.name).where(Employee.tenant_id == tenant,
                                                                         Employee.subject.in_(subjects))).all())
    local_ids = [subject[6:] for subject in subjects - names.keys() if subject.startswith('local:')]
    if local_ids:
        for identity, login in db.execute(select(LocalAccount.id, LocalAccount.login)
                                          .where(LocalAccount.tenant_id == tenant, LocalAccount.id.in_(local_ids))):
            names['local:' + identity] = login
    return {subject: names.get(subject, 'Администратор') for subject in subjects}


def present_global(settings, names):
    if settings is None:
        return GlobalSettings()
    return GlobalSettings(enabled=settings.enabled, version=settings.version, changed_at=utc(settings.updated_at),
                          changed_by=names.get(settings.updated_by), saved_task_codes=settings.saved_task_codes)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def global_status(db, user):
    tenant = user['tenant_id']
    settings = db.get(AIGlobalSettings, tenant)
    subjects = {settings.updated_by} if settings and settings.updated_by else set()
    return present_global(settings, actor_names(db, tenant, subjects))


def configure_global(body, user, db):
    settings = ai_global.set_enabled(db, user, body.enabled, body.version)
    subjects = {settings.updated_by} if settings.updated_by else set()
    result = present_global(settings, actor_names(db, user['tenant_id'], subjects))
    db.commit()
    return result


def changed_tasks(db, tenant):
    codes = {*service.TASKS, ai_global.ASSISTANT_TASK, ai_global.DISCOVERY_TASK}
    changed = {}
    events = db.scalars(select(Audit).where(Audit.tenant_id == tenant,
        Audit.action.in_((ai_global.TASK_CONFIGURED, ai_global.ENABLED, ai_global.DISABLED)))
        .order_by(Audit.created_at.desc(), Audit.id.desc()))
    for event in events:
        affected = [event.detail.get('task_code')] if event.action == ai_global.TASK_CONFIGURED else event.detail.get('task_codes', [])
        for code in codes.intersection(affected):
            changed[code] = event
            codes.remove(code)
        if not codes:
            break
    return changed


def status(response: Response, user, db):
    response.headers['Cache-Control'] = 'no-store'
    tenant = user['tenant_id']
    settings = db.get(AIGlobalSettings, tenant)
    routes = {(r.task_code, r.data_class): r for r in db.scalars(select(AIRouteConfig).where(AIRouteConfig.tenant_id == tenant))}
    at = now()
    month = at.strftime('%Y-%m')
    budgets = {key: amount(limit) for key, limit in db.execute(select(AIBudget.scope_key, AIBudget.monthly_limit_units).where(
        AIBudget.tenant_id == tenant, AIBudget.scope == 'task'))}
    spent = {key: amount(value) for key, value in db.execute(select(AIMonthLedger.scope_key, AIMonthLedger.spent_units).where(
        AIMonthLedger.tenant_id == tenant, AIMonthLedger.scope == 'task', AIMonthLedger.month == month))}
    changed = changed_tasks(db, tenant)
    subjects = {event.actor for event in changed.values()}
    if settings and settings.updated_by:
        subjects.add(settings.updated_by)
    names = actor_names(db, tenant, subjects)
    enabled = settings is None or settings.enabled
    unrouted = ai_global.unrouted_codes(db, tenant)
    budgets[ai_global.DISCOVERY_TASK], spent[ai_global.DISCOVERY_TASK] = ai_global.discovery_accounting(db, tenant, at)

    def present_task(code, label, active, config, can_request, managed_separately=False):
        event = changed.get(code)
        return TaskState(
            code=code, label=label, enabled=enabled and active,
            version=config.version if config else 0, can_request=can_request,
            changed_by=names.get(event.actor) if event else None, changed_at=utc(event.created_at) if event else None,
            monthly_budget=budgets.get(code), monthly_spent=spent.get(code, amount(0)), managed_separately=managed_separately,
        )

    tasks = []
    for task in service.TASKS.values():
        config = routes.get((task.code, task.data_class))
        images = task.code == 'card_images'
        active = task.code in unrouted if images else bool(config and config.enabled)
        tasks.append(present_task(task.code, task.label, active, config, service.authorized(task, user), images))
    assistant = next((route for route in routes.values() if route.task_code == ai_global.ASSISTANT_TASK), None)
    tasks.append(present_task(ai_global.ASSISTANT_TASK, ai_global.OTHER_TASK_LABELS[ai_global.ASSISTANT_TASK],
                              bool(assistant and assistant.enabled), assistant,
                              'team.write' in permissions(user) and bool({'head', 'admin'} & effective_roles(user)), True))
    tasks.append(present_task(ai_global.DISCOVERY_TASK, ai_global.OTHER_TASK_LABELS[ai_global.DISCOVERY_TASK],
                              ai_global.DISCOVERY_TASK in unrouted, None,
                              'ideas.write' in permissions(user), True))
    active_count = len({route.task_code for route in routes.values() if route.enabled} | unrouted) if enabled else 0
    return TaskSettingsStatus(provider='codex', provider_ready=codex_cli.binary() is not None, daily_limit=service.daily_limit(),
                              used_today=service.daily_used(db, tenant),
                              configurable='admin' in effective_roles(user) and 'team.write' in permissions(user),
                              tasks=tasks, active_task_count=active_count, global_settings=present_global(settings, names))


def configure(task_code: str, body: TaskSettings, user, db):
    task = service.spec(task_code)
    tenant = user['tenant_id']
    settings = ai_global.lock(db, tenant)
    if body.enabled and not settings.enabled:
        raise HTTPException(409, ai_global.OFF)
    if task.code == 'card_images':
        raise HTTPException(409, 'Изображения используют существующую конфигурацию раннера дизайна')
    row = service.route(db, tenant, task)
    if body.version != (row.version if row else 0):
        raise HTTPException(409, ai_global.STALE)
    if body.enabled and task.code in service.supplier_offer_ai.TASKS and (row is None or row.region != 'local'):
        raise HTTPException(409, 'Для обработки конфиденциальных предложений настройте локальный ИИ-маршрут')
    if body.enabled and (row is None or row.provider == 'codex') and codex_cli.binary() is None:
        raise HTTPException(409, 'Codex не найден на сервере')
    if row is None:
        defaults = {'timeout_seconds': 180, 'retries': 1} | service.ROUTE_DEFAULTS.get(task.code, {})
        row = AIRouteConfig(tenant_id=tenant, task_code=task.code, data_class=task.data_class, version=1,
                            provider='codex', model='codex', region='foreign', enabled=body.enabled, **defaults)
        db.add(row)
    else:
        row.enabled = body.enabled
        row.version += 1
    log(db, user, ai_global.TASK_CONFIGURED, {'task_code': task.code, 'enabled': body.enabled})
    db.commit()
    return {'code': task.code, 'enabled': body.enabled}
