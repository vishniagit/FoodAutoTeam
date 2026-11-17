"""Typed platform facade over packaging_ai's request, runner and saved projects."""
import os
from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import HTTPException, Response
from sqlalchemy import select

from ..models import SKU, Audit, now
from ..workspace_models import DesignAsset, DesignProject
from ..security import permissions
from ..domains import packaging_ai as core
from ..domains.design import serialize_design_write
from ..domains.platform_v3 import editor_schemas as s
from . import codex_design, codex_runner, platform_editor, ai_jobs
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
    return s.StudioImageJob(id=value['request_id'], sku_id=value['input']['sku_id'], status=phase,
        message={'queued': 'Задание в очереди. Если раннер занят, генерация начнётся после текущей работы.',
                 'running': 'Создаём изображение. Это может занять несколько минут.',
                 'done': 'Изображение готово. Проверьте детали товара перед сохранением.',
                 'failed': 'Генерация не завершена.'}[phase],
        asset_id=asset_id, image_url=platform_editor.asset_url(asset_id) if asset_id else None, error=error)


def history(db, user, sku_id):
    # The v2 projection includes older work, even when its local request manifest is gone.
    value = core.history(Response(), sku_id=sku_id, offset=0, limit=4, kind='product_card', user=user, db=db)
    items = []
    for p in value['items']:
        brief = db.scalar(select(DesignProject.brief).where(DesignProject.id == p['id'], DesignProject.tenant_id == user['tenant_id']))
        identity = brief.splitlines()[0].removeprefix('AI карточка · запуск ')
        items.append(s.StudioImageJob(id=identity, sku_id=sku_id, status='done', message=p['title'],
            asset_id=p['result_asset_id'], image_url=platform_editor.asset_url(p['result_asset_id']), error=None))
    # Pending work survives a reload, with the same job ID for subsequent polling.
    for manifest in reversed(codex_design.recent(user['tenant_id'], sku_id, limit=4)):
        job = present(db, user, manifest) if manifest['input'].get('deliverable') == 'product_card' else None
        if job and job.status != 'done':
            items.insert(0, job)
    items = items[:4]
    return s.StudioHistory(items=items, reason=None if items else 'Нет данных: для товара ещё не создавали изображения.')


def create(db, user, body):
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
