"""Tenant-wide AI switch, shared by settings writers and execution paths."""
from fastapi import HTTPException
from sqlalchemy import column, func, select, table
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from ..ai_models import AIGlobalSettings, AIRouteConfig
from ..discovery_models import DiscoveryPolicy, DiscoverySearch
from ..models import now
from .audit import log

OFF = 'ИИ выключен в настройках. Сначала включите ИИ целиком'
STALE = 'Настройки изменились. Обновите страницу'
ENABLED = 'ai.global_enabled'
DISABLED = 'ai.global_disabled'
TASK_CONFIGURED = 'ai.task_configured'
DISCOVERY_TASK = 'supplier_discovery'
ASSISTANT_TASK = 'system_assistant'
OTHER_TASK_LABELS = {ASSISTANT_TASK: 'Помощник', DISCOVERY_TASK: 'ИИ-поиск производителей'}


def is_enabled(db, tenant):
    return db.scalar(select(AIGlobalSettings.enabled).where(AIGlobalSettings.tenant_id == tenant)) is not False


def require_enabled(db, tenant):
    if not is_enabled(db, tenant):
        raise HTTPException(409, OFF)


def lock(db, tenant):
    # The first settings write, including a per-task write, locks the same tenant row.
    insert = sqlite_insert if db.get_bind().dialect.name == 'sqlite' else pg_insert
    db.execute(insert(AIGlobalSettings).values(tenant_id=tenant).on_conflict_do_nothing(index_elements=['tenant_id']))
    return db.scalar(select(AIGlobalSettings).where(AIGlobalSettings.tenant_id == tenant)
                     .with_for_update().execution_options(populate_existing=True))


def unrouted_codes(db, tenant):
    from .codex_runner import enabled as images_ready
    result = {'card_images'} if images_ready() else set()
    if db.scalar(select(DiscoveryPolicy.enabled).where(DiscoveryPolicy.tenant_id == tenant)):
        result.add(DISCOVERY_TASK)
    return result


def discovery_accounting(db, tenant, at):
    budget = db.scalar(select(DiscoveryPolicy.monthly_budget).where(DiscoveryPolicy.tenant_id == tenant))
    since = at.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = db.scalar(select(func.coalesce(func.sum(DiscoverySearch.estimated_cost), 0)).where(
        DiscoverySearch.tenant_id == tenant, DiscoverySearch.created_at >= since))
    return budget, spent


def set_enabled(db, user, enabled, version):
    tenant = user['tenant_id']
    settings = lock(db, tenant)
    if settings.version != version:
        raise HTTPException(409, STALE)
    if settings.enabled == enabled:
        return settings

    if enabled:
        codes, route_ids = settings.saved_task_codes, settings.saved_route_ids
        settings.saved_task_codes, settings.saved_route_ids = [], []
    else:
        routes = db.execute(select(AIRouteConfig.id, AIRouteConfig.task_code)
                            .where(AIRouteConfig.tenant_id == tenant, AIRouteConfig.enabled.is_(True))).all()
        route_ids = sorted(route.id for route in routes)
        codes = sorted({route.task_code for route in routes} | unrouted_codes(db, tenant))
        settings.saved_task_codes, settings.saved_route_ids = codes, route_ids

    if route_ids:
        # A lightweight table leaves the route's ORM onupdate timestamp untouched.
        routes = table(AIRouteConfig.__tablename__, column('id'), column('tenant_id'), column('enabled'), column('version'))
        db.execute(routes.update().where(routes.c.tenant_id == tenant, routes.c.id.in_(route_ids))
                   .values(enabled=enabled, version=routes.c.version + 1))
    settings.enabled = enabled
    settings.version += 1
    settings.updated_by, settings.updated_at = user['id'], now()
    log(db, user, ENABLED if enabled else DISABLED, {'enabled': enabled, 'task_codes': codes})
    return settings
