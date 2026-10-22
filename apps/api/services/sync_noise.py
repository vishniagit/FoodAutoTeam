"""A request limit is a wait; a lasting outage or final refusal needs a person."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job
from .sla import utc


def limited(message): return (message or '').startswith('Площадка ограничила запросы')


def candidate(stream, job, provider, instant):
    from .settings_v2 import KINDS
    name=KINDS.get(stream.kind,stream.kind).lower()
    message = (job.error if job and job.error else stream.error) or ''
    if limited(message): return None
    kind = (job.result or {}).get('failure_kind') if job else None
    if provider == 'ozon' and (kind == 'capability' or 'подписк' in message.casefold()):
        return 'ozon-access', ('Проверить доступ Ozon: часть источников требует подписки или дополнительных прав', 'normal')
    transient = message.startswith(('Нет связи с API площадки', 'Загрузка заняла более 15 минут'))
    refused=message.casefold().replace('ё','е').startswith('ключ отклонен')
    terminal = refused or bool(job and job.status == 'failed' and message and not transient)
    lasting = bool(stream.error_since and utc(instant) - utc(stream.error_since) >= timedelta(hours=6))
    if message and (terminal or lasting):
        return stream.id, (f'Исправить загрузку {provider.upper()} · {name}: {message}', 'high')
    if not message and stream.enabled and stream.last_success_at and utc(instant) - utc(stream.last_success_at) >= timedelta(minutes=max(360, stream.interval_minutes * 3)):
        return stream.id, (f'Загрузка {provider.upper()} · {name} не обновлялась с {utc(stream.last_success_at).astimezone(ZoneInfo("Europe/Moscow")):%d.%m %H:%M} — проверьте фоновую загрузку', 'high')
    return None


def candidates(db, tenant, instant):
    accounts = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    latest = {}
    ranked=select(Job.id,func.row_number().over(partition_by=Job.stream_id,order_by=(Job.created_at.desc(),Job.id.desc())).label('position')).where(Job.tenant_id==tenant).subquery()
    for job in db.scalars(select(Job).join(ranked,ranked.c.id==Job.id).where(ranked.c.position==1)):
        latest[job.stream_id] = job
    active = {}; known = {'ozon-access'}
    for stream in db.scalars(select(Stream).where(Stream.tenant_id == tenant)):
        known.add(stream.id)
        item = candidate(stream, latest.get(stream.id), accounts.get(stream.account_id, ''), instant)
        if item: active[item[0]] = item[1]
    return active, known


def record_failure(db, stream, job, provider, instant):
    from .operations import exception_task, resolve_task
    item = candidate(stream, job, provider, instant)
    if limited(job.error):
        resolve_task(db, stream.tenant_id, 'marketplace_sync', stream.id)
    if item:
        ref, (title, priority) = item
        from .workspace_signals import quiet
        if ref not in quiet(db, stream.tenant_id, 'marketplace_sync', 1, instant):
            exception_task(db, stream.tenant_id, 'marketplace_sync', ref, title, 'admin', priority)
        if ref != stream.id: resolve_task(db, stream.tenant_id, 'marketplace_sync', stream.id)
