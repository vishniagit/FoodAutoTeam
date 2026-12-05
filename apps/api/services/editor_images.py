"""Typed platform facade over packaging_ai's request, runner and saved projects."""
import os
from datetime import datetime, timezone
from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import HTTPException, Response
from sqlalchemy import and_, select

from ..models import SKU, Audit, now
from ..workspace_models import DesignAsset, DesignProject
from ..security import permissions
from ..domains import packaging_ai as core
from ..domains.design import serialize_design_write
from ..domains.platform_v3 import editor_schemas as s
from . import ai_global, codex_design, codex_runner, platform_editor, ai_jobs
from .platform_editor import PUBLISHABLE_ACTIONS
from .ai_gateway import lock_budgets, user_key, units
from .audit import log
from .operations import owned


def status(user):
    writable = 'content.write' in permissions(user)
    connected = (os.getenv('PLATFORM_MODE', 'false').lower() == 'true' and not user.get('demo')
                 and user['tenant_id'] == os.getenv('PACKAGING_CODEX_TENANT_ID', 'demo'))
    ready = connected and codex_runner.enabled()
    reason = ('Доступен только просмотр истории: нет права создавать изображения.' if not writable else
              'Генератор изображений не подключён к организации. Обратитесь к администратору.' if not connected else
              'Раннер изображений выключен. Обратитесь к администратору.' if not ready else None)
    return s.StudioStatus(can_write=writable, runner_ready=ready, reason=reason)


def request(db, user, job_id):
    try:
        identity = str(UUID(job_id))
    except ValueError:
        raise HTTPException(404, 'Задание изображений не найдено') from None
    try:
        value = codex_design.read(user['tenant_id'], identity)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        prefix = f'AI карточка · запуск {identity}\n'
        project = db.scalar(select(DesignProject).where(DesignProject.tenant_id == user['tenant_id'],
            DesignProject.brief.startswith(prefix)).limit(1))
        if project is None:
            raise
        value = {'request_id': identity, 'input': {'sku_id': project.sku_id, 'deliverable': 'product_card'},
                 'saved_projects': core.saved(db, user['tenant_id'], prefix)}
    if value['input'].get('deliverable') != 'product_card':
        raise HTTPException(404, 'Задание изображений не найдено')
    owned(db, SKU, value['input']['sku_id'], user['tenant_id'])
    return value


def present(db, user, value):
    state = {'projects': value['saved_projects'], 'status': 'completed'} if 'saved_projects' in value else core.codex_view(db, user, value)
    projects = state['projects']
    run = state.get('run') or {}
    phase = ('done' if projects else 'failed' if state['status'] == 'needs_update' else
             run.get('state') if run.get('state') in ('running', 'failed') else 'queued')
    asset_id = projects[0]['result_asset_id'] if projects else None
    error = ('Товар изменился. Обновите его и создайте новый вариант.' if state['status'] == 'needs_update' else
             str(run.get('error') or 'Не удалось создать изображение. Попробуйте новый вариант.') if phase == 'failed' else None)
    sku = db.get(SKU, value['input']['sku_id'])
    created = None
    if run.get('started_at'):
        created = datetime.fromtimestamp(run['started_at'], timezone.utc)
    elif asset_id:
        created = db.scalar(select(DesignProject.created_at).where(DesignProject.tenant_id == user['tenant_id'],
            DesignProject.result_asset_id == asset_id).limit(1))
    return s.StudioImageJob(id=value['request_id'], sku_id=value['input']['sku_id'], status=phase,
        sku_code=sku.code if sku else None, sku_name=sku.name if sku else None, created_at=instant(created),
        card_kind=value['input'].get('card_kind'), prompt=value['input'].get('instructions'),
        saved=bool(asset_id and saved_assets(db, user, [asset_id])),
        message={'queued': 'Задание в очереди. Если раннер занят, генерация начнётся после текущей работы.',
                 'running': 'Создаём изображение. Это может занять несколько минут.',
                 'done': 'Изображение готово. Проверьте детали товара перед сохранением.',
                 'failed': 'Генерация не завершена.'}[phase],
        asset_id=asset_id, image_url=platform_editor.asset_url(asset_id) if asset_id else None, error=error)


def instant(value):
    """ISO time in UTC; SQLite returns naive datetimes that are UTC."""
    if value is None:
        return None
    return (value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def saved_assets(db, user, ids):
    """Asset IDs already in the product media (saved, exported or PhotoCraft-saved)."""
    if not ids:
        return set()
    return set(db.scalars(select(Audit.detail['asset_id'].as_string()).where(Audit.tenant_id == user['tenant_id'],
        Audit.action.in_(PUBLISHABLE_ACTIONS), Audit.detail['asset_id'].as_string().in_(ids))))


def history(db, user, sku_id=None, limit=4):
    """One product's latest AI card images, or (E26, no `sku_id`) the tenant-wide gallery and queue."""
    tenant = user['tenant_id']
    if sku_id:
        owned(db, SKU, sku_id, tenant)
    prefix = 'AI карточка · запуск '
    # The v2 projection includes older work, even when its local request manifest is gone.
    query = select(DesignProject.sku_id, DesignProject.title, DesignProject.result_asset_id, DesignProject.brief,
        DesignProject.created_at, SKU.code, SKU.name).join(SKU, and_(SKU.id == DesignProject.sku_id,
        SKU.tenant_id == tenant)).where(DesignProject.tenant_id == tenant, DesignProject.brief.startswith(prefix))
    if sku_id:
        query = query.where(DesignProject.sku_id == sku_id)
    rows = db.execute(query.order_by(DesignProject.created_at.desc(), DesignProject.id.desc()).limit(limit)).all()
    stored = saved_assets(db, user, [row.result_asset_id for row in rows])
    done = []
    for row in rows:
        identity = row.brief.splitlines()[0].removeprefix(prefix)
        try:
            manifest = codex_design.read(tenant, identity)['input']
        except (HTTPException, ValueError):
            manifest = {}
        done.append(s.StudioImageJob(id=identity, sku_id=row.sku_id, status='done', message=row.title,
            asset_id=row.result_asset_id, image_url=platform_editor.asset_url(row.result_asset_id), error=None,
            sku_code=row.code, sku_name=row.name, created_at=instant(row.created_at),
            card_kind=manifest.get('card_kind'), prompt=manifest.get('instructions'),
            saved=row.result_asset_id in stored))
    # Pending and failed work survives a reload, with the same job ID for subsequent polling.
    active, failed = [], []
    for manifest in codex_design.recent(tenant, sku_id, limit=max(limit, 8)):
        if manifest['input'].get('deliverable') != 'product_card':
            continue
        try:
            job = present(db, user, manifest)
        except HTTPException:
            continue  # A product of another tenant or one removed since the request.
        if job.status in ('queued', 'running'):
            active.append(job)
        elif job.status == 'failed':
            failed.append(job)
    rest = sorted(done + failed, key=lambda job: job.created_at or '', reverse=True)
    # Running first, then the queue oldest first: the client numbers queue positions in this order.
    active.sort(key=lambda job: (job.status != 'running', job.created_at or ''))
    items = active + rest[:max(0, limit - len(active))]
    empty = ('Нет данных: для товара ещё не создавали изображения.' if sku_id else
             'Нет данных: изображения ещё не создавали.')
    return s.StudioHistory(items=items, reason=None if items else empty)


def create(db, user, body):
    ai_global.require_enabled(db, user['tenant_id'])
    sku = owned(db, SKU, body.sku_id, user['tenant_id'])
    identity = uuid5(NAMESPACE_URL, 'slimteam:editor:images:' + user['tenant_id'] + ':' + body.idempotency_key)
    try:
        previous = codex_design.read(user['tenant_id'], identity)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        previous = None
    generation = core.GenerationInput(sku_id=sku.id,
        sku_version=previous['input']['sku_version'] if previous else sku.version,
        mode='refine' if body.mode == 'edit' else 'create', instructions=body.prompt,
        card_kind=body.card_kind, keep_brand_logo=body.keep_logo, deliverable='product_card',
        source_asset_ids=[body.source_asset_id] if body.source_asset_id else [], request_id=identity)
    if previous:
        if core.fingerprint(generation) != previous['fingerprint']:
            raise HTTPException(409, 'Ключ уже использован для другого задания. Создайте новый вариант.')
        # If starting the process failed before a run record was written, a
        # manual retry can start this same immutable request without a duplicate.
        view = core.codex_view(db, user, previous)
        if view['status'] == 'waiting_for_codex' and not view['run'] and status(user).runner_ready:
            core.autorun(db, user, previous)
        return present(db, user, previous)
    availability = status(user)
    if not availability.runner_ready:
        raise HTTPException(503, availability.reason)
    core.prepare(db, user, generation)
    # Reuse the image queue's existing budget policy; no paid image API is involved.
    serialize_design_write(db, user)
    for scope, key in (('tenant', '*'), ('task', 'card_images'), ('user', user_key(user['id']))):
        ai_jobs.ensure_budget(db, user['tenant_id'], scope, key)
    for budget, ledger in lock_budgets(db, user['tenant_id'], 'card_images', user_key(user['id']), now().strftime('%Y-%m')):
        if ledger.spent_units + ledger.reserved_units + units(ai_jobs.ESTIMATE) > budget.monthly_limit_units:
            raise HTTPException(409, 'Месячный бюджет ИИ исчерпан. Обратитесь к администратору.')
    value = core.create_codex_request(generation, user, db, platform_editor=True)
    return present(db, user, value)


def save(db, user, job_id):
    value = request(db, user, job_id)
    job = present(db, user, value)
    if job.status != 'done' or not job.asset_id:
        raise HTTPException(409, 'Сначала дождитесь готового изображения')
    serialize_design_write(db, user)
    row = db.scalar(select(DesignAsset).where(DesignAsset.id == job.asset_id,
        DesignAsset.tenant_id == user['tenant_id']).with_for_update())
    if row is None:
        raise HTTPException(404, 'Изображение товара не найдено')
    if row.sku_id != job.sku_id:
        raise HTTPException(404, 'Изображение товара не найдено')
    existing = db.scalar(select(Audit.id).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'editor.image_saved',
        Audit.detail['asset_id'].as_string() == row.id))
    if not existing:
        log(db, user, 'editor.image_saved', {'asset_id': row.id, 'sku_id': row.sku_id, 'job_id': job.id})
    db.commit()
    return platform_editor.asset_view(row, len(row.data))
