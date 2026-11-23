"""P18 adapters. Core endpoints own validation, CAS, transactions and audit.

No connector execution, bot polling, credentials or model generation here.
"""
from typing import Any
import base64
import binascii
import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...domains import (
    ai_gateway, catalog, cash_ledger, knowledge, marketplace_work,
    prompts, queue_health, request_metrics, streams, telegram_report_bot,
    telegram_reports, warehouse_stock,
)
from ...security import db_session, require
from .ops_common import private_response

router = APIRouter(tags=['platform-admin-knowledge'], dependencies=[Depends(private_response)])


def ai_admin(user=Depends(require('team.write'))):
    from ...domains.ai_jobs import owner
    return owner(user)


class AITaskSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    version: int = Field(ge=0, strict=True)


@router.get('/settings/ai/tasks', response_model=dict[str, Any])
def ai_tasks(response: Response, user=Depends(ai_admin), db=Depends(db_session)):
    from ...domains.ai_jobs import status
    return status(response, user, db)


@router.put('/settings/ai/tasks/{task_code}', response_model=dict[str, Any])
def configure_task(task_code: str, body: AITaskSettings, user=Depends(ai_admin), db=Depends(db_session)):
    from ...domains.ai_jobs import configure, TaskSettings
    return configure(task_code, TaskSettings(**body.model_dump()), user, db)


class WarehouseFile(warehouse_stock.FileInput):
    model_config = ConfigDict(extra='forbid')
    preview_hash: str | None = Field(None, pattern=r'^[a-f0-9]{64}$')


@router.post('/supply/warehouse/file', response_model=dict[str, Any])
def warehouse_file(body: WarehouseFile, user=Depends(require('procurement.write')), db=Depends(db_session)):
    from ...models import SKU
    from ...services import onec_stock as stock
    from ...services.catalog_code_reservation import writer_lease
    try:
        data = base64.b64decode(body.content_base64, validate=True)
        items, as_of, warnings = stock.parse(stock.file_rows(data, body.filename))
        if not body.dry_run:
            writer_lease(db)
            stock.integration_lock(db, user['tenant_id'])
            # Lock catalog quantities before checking the preview and applying it.
            list(db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.id).with_for_update()))
        options = dict(source='file', filename=body.filename, warnings=warnings)
        preview = stock.load(db, user, items, body.as_of or as_of, dry_run=True, **options)
        fingerprint = hashlib.sha256(json.dumps(preview, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if not body.dry_run and body.preview_hash != fingerprint:
            raise HTTPException(409, 'Остатки или сопоставление изменились; повторите предпросмотр')
        result = preview if body.dry_run else stock.load(db, user, items, body.as_of or as_of, dry_run=False, **options)
        db.commit()
        return {**result, 'preview_hash': fingerprint}
    except (ValueError, binascii.Error) as error:
        db.rollback()
        raise HTTPException(409 if isinstance(error, stock.Stale) else 422,
                            str(error) if isinstance(error, stock.StockError) else 'Файл не прочитан') from None


def safe_job(value):
    # public_job includes raw connector error text in progress/results.
    return {key: value[key] for key in (
        'id', 'kind', 'since', 'until', 'status', 'next_attempt_at',
        'waiting', 'pages', 'attempts') if key in value}


class MarketplaceStreamSettings(marketplace_work.StreamInput):
    model_config = ConfigDict(extra='forbid')


class CaptureRequest(marketplace_work.Capture):
    model_config = ConfigDict(extra='forbid')


@router.put('/settings/streams/{identity}', response_model=dict[str, Any])
def configure_stream(identity: str, body: MarketplaceStreamSettings,
                     user=Depends(require('integrations.write')), db=Depends(db_session)):
    return marketplace_work.configure(identity, body, user, db)


@router.get('/settings/streams', response_model=dict[str, Any])
def marketplace_streams(user=Depends(require('integrations.read')), db=Depends(db_session)):
    from ...models import now
    from ...services import attention_rules, dd2_attention
    from ...services.marketplace_work import CONTRACTS, request_pause
    value = marketplace_work.sources(user, db)
    value['request_limits'] = [
        {'provider': provider, 'kind': kind, 'seconds': request_pause(provider, kind)}
        for provider, kind in sorted(CONTRACTS)
    ]
    attention = attention_rules.read(db, user)
    instant = now()
    for account in value['accounts']:
        for stream in account['streams']:
            state = 'off' if not stream['enabled'] else 'unsupported' if not stream['supported'] else 'error' if stream['error'] else 'ok'
            signal = dd2_attention.sync(attention, {**stream, 'state': state}, instant)
            if signal:
                stream['attention'] = signal.model_dump(mode='json')
            from ...connectors.ads_search import INTERVALS
            if stream['kind'] in INTERVALS:
                continue  # MS3 errors are selected from fixed connector messages.
            from ...services import sync_messages
            stream['error'] = sync_messages.public(stream['error'], 'Ошибка загрузки; проверьте доступ источника')
            if not stream['enabled'] and 'next_request_at' in stream:
                stream['next_request_at'] = None  # a switched-off stream has no next request
            stream['limitation'] = stream['error'] or (
                'Контракт источника пока не подтверждён' if not stream['supported'] else None)
    value['jobs'] = [safe_job(job) for job in value['jobs']]
    for job in value['jobs']:
        if signal := dd2_attention.error(attention, job['status']):
            job['attention'] = signal.model_dump(mode='json')
    return value


@router.get('/settings/local-stream-accounts', response_model=list[dict[str, Any]])
def local_stream_accounts(user=Depends(require('integrations.read')), db=Depends(db_session)):
    from ...domains.platform import accounts
    # The legacy admin projection includes secret_ref/scopes. Never expose them.
    return [{key: row[key] for key in ('id', 'system', 'name', 'status')} for row in accounts(user, db)]


@router.post('/settings/accounts/{identity}/capture', response_model=dict[str, Any], status_code=202)
def capture(identity: str, body: CaptureRequest,
            user=Depends(require('marketplace_reports.sync')), db=Depends(db_session)):
    return safe_job(marketplace_work.capture(identity, body, user, db))


# Explicit aliases preserve the original dependency graph, body types and
# errors. New platform paths are included in the generated platform client.
ALIASES = [
    ('/settings/local-streams/templates', ['GET'], streams.templates, 200, list[dict[str, Any]]),
    ('/settings/local-streams', ['GET'], streams.streams, 200, list[dict[str, Any]]),
    ('/settings/local-streams', ['POST'], streams.create, 201, dict[str, Any]),
    ('/settings/local-streams/{identity}', ['PUT'], streams.edit, 200, dict[str, Any]),
    ('/settings/local-streams/{identity}/batches', ['GET'], streams.batches, 200, list[dict[str, Any]]),
    ('/settings/local-streams/{identity}/checkpoints', ['GET'], streams.checkpoints, 200, list[dict[str, Any]]),
    ('/settings/local-streams/{identity}/checkpoint', ['PUT'], streams.checkpoint, 200, dict[str, Any]),
    ('/settings/local-streams/{identity}/reprocess', ['POST'], streams.request_reprocess, 201, dict[str, Any]),
    ('/settings/reprocess-requests', ['GET'], streams.requests, 200, list[dict[str, Any]]),
    ('/settings/reprocess-requests/{identity}', ['PATCH'], streams.request_action, 200, dict[str, Any]),
    ('/settings/queues', ['GET'], queue_health.get_health, 200, dict[str, Any]),
    ('/settings/queues', ['PUT'], queue_health.save_settings, 200, dict[str, Any]),
    ('/settings/queues/{identity}/requeue', ['POST'], queue_health.requeue, 200, dict[str, Any]),
    ('/settings/request-metrics', ['GET'], request_metrics.get_metrics, 200, request_metrics.MetricsSnapshot),
    ('/settings/telegram', ['GET'], telegram_reports.settings, 200, dict[str, Any]),
    ('/settings/telegram', ['PUT'], telegram_reports.save, 200, dict[str, Any]),
    ('/settings/telegram/presets', ['GET'], telegram_reports.presets, 200, telegram_reports.config.PresetCatalog),
    ('/settings/telegram/preview', ['POST'], telegram_reports.preview, 200, dict[str, Any]),
    ('/settings/telegram/history', ['GET'], telegram_reports.history, 200, dict[str, Any]),
    ('/settings/telegram/bot', ['GET'], telegram_report_bot.status, 200, dict[str, Any]),
    ('/settings/telegram/bot/link', ['POST'], telegram_report_bot.link, 200, dict[str, Any]),
    ('/settings/telegram/bot/revoke', ['POST'], telegram_report_bot.revoke, 200, dict[str, Any]),
    ('/team/knowledge/roles', ['GET'], knowledge.role_options, 200, dict[str, str]),
    ('/team/knowledge/manage', ['GET'], knowledge.manage, 200, list[dict[str, Any]]),
    ('/team/knowledge/manage/{document_id}', ['GET'], knowledge.manage_detail, 200, dict[str, Any]),
    ('/team/knowledge', ['POST'], knowledge.create, 201, dict[str, Any]),
    ('/team/knowledge/{document_id}/versions', ['POST'], knowledge.append, 201, dict[str, Any]),
    ('/team/knowledge/{document_id}/versions', ['GET'], knowledge.versions, 200, list[dict[str, Any]]),
    ('/team/knowledge/{document_id}/versions/{version_id}', ['GET'], knowledge.detail, 200, dict[str, Any]),
    ('/team/knowledge/{document_id}/archive', ['PATCH'], knowledge.archive, 200, dict[str, Any]),
    ('/quick-create/product', ['POST'], catalog.create, 201, dict[str, Any]),
    ('/quick-create/expense', ['POST'], cash_ledger.create, 201, dict[str, Any]),
    ('/quick-create/expense-options', ['GET'], cash_ledger.dictionary, 200, dict[str, Any]),
]

for path, methods, endpoint, status, model in ALIASES:
    router.add_api_route(path, endpoint, methods=methods, status_code=status,
                         response_model=model, name='p18_' + endpoint.__module__.rsplit('.', 1)[-1] + '_' + endpoint.__name__)

# P18 deliberately narrows gateway and prompt administration to admin, as does
# the existing /ai-jobs task configurator. Head alone cannot change AI policy.
AI_ALIASES = [
    ('/settings/ai/admin', ['GET'], ai_gateway.overview, 200, dict[str, Any]),
    ('/settings/ai/budgets', ['PUT'], ai_gateway.budget_save, 200, dict[str, Any]),
    ('/settings/ai/prompts', ['GET'], prompts.families, 200, list[dict[str, Any]]),
    ('/settings/ai/prompts/tasks', ['GET'], prompts.tasks, 200, list[dict[str, Any]]),
    ('/settings/ai/prompts', ['POST'], prompts.create, 201, dict[str, Any]),
    ('/settings/ai/prompts/{family_id}/versions', ['GET'], prompts.versions, 200, list[dict[str, Any]]),
    ('/settings/ai/prompts/{family_id}/versions', ['POST'], prompts.append_version, 201, dict[str, Any]),
    ('/settings/ai/prompts/{family_id}/evals', ['GET'], prompts.evals, 200, list[dict[str, Any]]),
    ('/settings/ai/prompts/versions/{version_id}/evaluate', ['POST'], prompts.run_eval, 201, dict[str, Any]),
    ('/settings/ai/prompts/{family_id}/activate', ['POST'], prompts.activate, 200, dict[str, Any]),
]

for path, methods, endpoint, status, model in AI_ALIASES:
    router.add_api_route(path, endpoint, methods=methods, status_code=status, response_model=model,
                         dependencies=[Depends(ai_admin)], name='p18_ai_' + endpoint.__name__)
