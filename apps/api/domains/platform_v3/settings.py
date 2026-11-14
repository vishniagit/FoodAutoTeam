"""P12 settings; credentials are never returned and automation is read-only."""
import os
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...security import db_session, require, actor, permissions
from ...ai_job_models import AIJob
from ...services import settings_v2, audit_v2, ai_jobs, telegram_report_settings
from ...domains import notification_settings, sessions as session_api, ai_gateway
from . import ops_schemas as s
from .ops_common import private_response

router = APIRouter(prefix='/settings', tags=['platform-settings'], dependencies=[Depends(private_response)])


@router.get('/integrations', response_model=s.Integrations)
def integrations(user=Depends(require('integrations.read')), db=Depends(db_session)):
    data = settings_v2.overview(db, user)
    # Explicit allowlist: no secret_ref, provider response, raw error or token suffix.
    tokens = {provider: 'задан' if all(os.getenv(k) for k in keys) else 'не задан' for provider, keys in {
        'wb': ('WB_API_TOKEN',), 'ozon': ('OZON_CLIENT_ID', 'OZON_API_KEY'), 'ym': ('YANDEX_API_TOKEN',),
    }.items()}
    return {'streams': data['streams'], 'tokens': tokens}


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
def automation(user=Depends(require('automation.write'))):
    flags = {name: os.getenv(name, 'false').lower() == 'true' for name in (
        'AUTOPILOT_LIVE_WRITES', 'MP_CATALOG_SYNC_ENABLED', 'TELEGRAM_REPORT_MENU_ENABLED')}
    kinds = [kind for kind in os.getenv('AUTOPILOT_LIVE_KINDS', '').split(',') if kind]
    return {'read_only': True, 'flags': flags, 'live_kinds': kinds}
