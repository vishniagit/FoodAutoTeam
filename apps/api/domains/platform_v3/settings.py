"""P12 settings; credentials are never returned and automation is read-only."""
import os
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...security import db_session, require, actor, permissions
from ...ai_job_models import AIJob
from ...services import settings_v2, audit_v2, ai_jobs, telegram_report_settings, onec_stock, integration_requests
from ...services import system_health
from ...domains import notification_settings, sessions as session_api, ai_gateway
from . import ops_schemas as s
from .ops_common import private_response

router = APIRouter(prefix='/settings', tags=['platform-settings'], dependencies=[Depends(private_response)])


@router.get('/system-health', response_model=system_health.SystemHealthResponse)
def health_screen(user=Depends(require('system_health.read')), db=Depends(db_session)):
    return system_health.view(db, user['tenant_id'])


@router.get('/integrations', response_model=s.Integrations)
def integrations(user=Depends(require('integrations.read')), db=Depends(db_session)):
    from ...models import now
    from ...services import calc_settings, stream_health
    from ...services.marketplace_work import instant
    at = now()
    # Explicit allowlist: no secret_ref, provider response, raw error or token suffix.
    tokens = {provider: 'задан' if all(os.getenv(k) for k in keys) else 'не задан' for provider, keys in {
        'wb': ('WB_API_TOKEN',), 'ozon': ('OZON_CLIENT_ID', 'OZON_API_KEY'), 'ym': ('YANDEX_API_TOKEN',),
    }.items()}
    streams = stream_health.integration_rows(db, user['tenant_id'])
    for stream in streams:
        need = stream['connection_need']
        stream['connection_hint'] = integration_requests.hint(stream['provider'], stream['kind'], need)
        if need:
            stream['connection_request'] = integration_requests.recent(
                stream['connection_task_id'], stream['connection_requested_at'], at)
    warehouse = onec_stock.overview(db, user['tenant_id'])['snapshot']
    tenant = user['tenant_id']
    onec_hours = calc_settings.get(db, tenant, 'sync.onec_stale_hours')
    sheets_hours = calc_settings.get(db, tenant, 'sync.sheets_stale_hours')
    stale = bool(warehouse and at - instant(warehouse['loaded_at']) > timedelta(hours=onec_hours))
    sources = [{'provider': 'onec', 'name': 'Склад фулфилмента (1С)',
                'state': 'stale' if stale else 'ok' if warehouse else 'no_data',
                'last_success_at': warehouse['loaded_at'] if warehouse else None,
                'as_of': warehouse['as_of'] if warehouse else None, 'stale': stale,
                'reason': f'1С не присылала новый снимок больше {onec_hours} ч. Проверьте обмен в 1С.' if stale else
                          'Снимок остатков ещё не загружен. Проверьте обмен в 1С.' if not warehouse else None}]
    # Linked documents can contain payroll. Only project metadata of visible sources.
    from ...finance_source_models import FinancialLinkedSource
    from ...services.cash_ledger import can_payroll
    can_private = 'finance.read' in permissions(user) and can_payroll(db, user)
    for source in db.scalars(select(FinancialLinkedSource).where(FinancialLinkedSource.tenant_id == user['tenant_id'])):
        if 'finance.read' not in permissions(user) or source.configuration.get('private', True) and not can_private:
            continue
        stale = bool(source.last_success_at and source.enabled and
                     at - instant(source.last_success_at) > timedelta(hours=sheets_hours))
        sources.append({'provider': 'google_sheets', 'name': 'Google Sheets',
                        'state': 'stale' if stale else 'error' if source.last_error_code else 'ok' if source.last_success_at else 'no_data',
                        'last_success_at': source.last_success_at, 'next_attempt_at': source.next_run_at if source.enabled else None,
                        'stale': stale,
                        'reason': f'Больше {sheets_hours} ч без загрузки. Проверьте таблицу в «Синхронизациях».' if stale else
                                  'Проверьте доступ к таблице и историю загрузок в «Синхронизациях».' if source.last_error_code else
                                  'Первой загрузки ещё не было. Проверьте источник в «Синхронизациях».' if not source.last_success_at else None})
    if not any(row['provider'] == 'google_sheets' for row in sources):
        sources.append({'provider': 'google_sheets', 'name': 'Google Sheets', 'state': 'no_data',
                        'reason': 'Нет доступных подключённых таблиц', 'last_success_at': None})
    return {'streams': streams, 'tokens': tokens, 'sources': jsonable_encoder(sources),
            'write_access': {provider: 'Права на запись не проверены' for provider in tokens},
            'connection_owner': integration_requests.view(db, user)}


@router.put('/integrations/owner', response_model=s.ConnectionOwner)
def connection_owner(body: s.ConnectionOwnerInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    return integration_requests.save(db, user, body)


@router.post('/integrations/streams/{identity}/request', response_model=s.ConnectionResponse)
def request_connection(identity: str, user=Depends(require('integrations.request')), db=Depends(db_session)):
    return integration_requests.request(db, user, identity)


@router.get('/notifications', response_model=s.Notifications)
def notifications(user=Depends(require('notifications.read')), db=Depends(db_session)):
    connection = telegram_report_settings.connection(user['tenant_id'])
    telegram = {key: connection[key] for key in ('token_configured', 'tenant_bound', 'ready')}
    if 'team.write' in permissions(user):
        telegram['report'] = telegram_report_settings.present(db, user)
    return jsonable_encoder({'preferences': notification_settings.presentation(notification_settings.owned(db, user)), 'telegram': telegram})


@router.put('/notifications', response_model=s.Data)
def save_notifications(body: notification_settings.Settings, response: Response,
                       user=Depends(require('notifications.read')), db=Depends(db_session)):
    return notification_settings.save_settings(body, response, user, db)


@router.get('/audit', response_model=s.AuditScreen)
def audit(people: bool = True, area: str | None = Query(None, max_length=40), days: int = Query(30, ge=1, le=365),
          q: str | None = Query(None, max_length=120), before: str | None = Query(None, max_length=40),
          user=Depends(require('audit.read')), db=Depends(db_session)):
    return audit_v2.listing(db, user, people, area, days, q, before)


@router.get('/sessions', response_model=s.Sessions)
def sessions(request: Request, response: Response, scope: Literal['own', 'tenant'] = 'own',
             user=Depends(actor), db=Depends(db_session)):
    return jsonable_encoder(session_api.list_sessions(request, response, scope, {**user, 'demo': user.get('demo', False)}, db))


@router.post('/sessions/revoke-others', response_model=s.RevokedSessions)
def revoke_others(request: Request, response: Response, user=Depends(actor), db=Depends(db_session)):
    return session_api.revoke_own(session_api.RevokeOwn(include_current=False), request, response,
                                  {**user, 'demo': user.get('demo', False)}, db)


@router.get('/ai', response_model=s.AISettings)
def ai(response: Response, user=Depends(require('notifications.read')), db=Depends(db_session)):
    query = select(AIJob).where(AIJob.tenant_id == user['tenant_id'])
    if 'team.write' not in permissions(user):
        query = query.where(AIJob.requested_by == user['id'])
    # Queue metadata cannot disclose another person's prompts or generated text.
    jobs = db.scalars(query.order_by(AIJob.created_at.desc(), AIJob.id).limit(100))
    queue = [{key: getattr(job, key) for key in ('id', 'task_code', 'status', 'created_at', 'finished_at', 'attempts')} for job in jobs]
    return jsonable_encoder({'gateway': ai_gateway.overview(response, user, db), 'queue': queue,
                             'daily_limit': ai_jobs.daily_limit(), 'slots': int(os.getenv('AI_JOBS_SLOTS', '2'))})


@router.get('/automation', response_model=s.Automation)
def automation(user=Depends(require('automation.write')), db=Depends(db_session)):
    flags = {name: os.getenv(name, 'false').lower() == 'true' for name in (
        'AUTOPILOT_LIVE_WRITES', 'MP_CATALOG_SYNC_ENABLED', 'TELEGRAM_REPORT_MENU_ENABLED')}
    kinds = [kind for kind in os.getenv('AUTOPILOT_LIVE_KINDS', '').split(',') if kind]
    rules = settings_v2.overview(db, user)['rules']
    return jsonable_encoder({'read_only': True, 'flags': flags, 'live_kinds': kinds, 'rules': rules})
