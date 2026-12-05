"""Read local operational evidence and deliver tenant-scoped inbox alerts."""
from dataclasses import dataclass
from datetime import datetime, timedelta, time
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.orm import Session

from ..local_account_models import LocalAccount
from ..marketplace_work_models import MarketplaceAccount, MarketplaceStream
from ..models import Notification, now
from ..queue_models import QueueDelivery
from ..system_health_models import SystemHealthCheck
from ..workspace_models import OutboxEvent
from . import calc_settings, onec_stock
from .audit import log
from .queue_health import utc
from .settings_v2 import KINDS, PROVIDERS
from .backup_receipts import OFFSITE_BACKUP, receipts

INTERVAL = timedelta(minutes=10)
ALERT_INTERVAL = timedelta(days=1)
NOTICE_KIND = 'system.health'
SYSTEM_LINK = '/settings?tab=system'
HELP_LINK = '/help?section=settings#settings-system'
CHECKS = {
    'local_backup': ('Локальный бэкап', HELP_LINK, 'Как проверить бэкап'),
    'offsite_backup': ('Внешний бэкап', HELP_LINK, 'Как проверить внешнюю копию'),
    'disk': ('Место на диске', HELP_LINK, 'Что проверить на сервере'),
    'onec': ('Снимок склада 1С', '/settings?tab=onec', 'Открыть склад 1С'),
    'marketplaces': ('Потоки площадок', '/settings?tab=synchronizations', 'Открыть синхронизации'),
    'nightly': ('Ночная проверка', HELP_LINK, 'Где найти отчёт'),
    'queue': ('Очередь воркера', HELP_LINK, 'Как проверить очередь'),
    'finance_sources': ('Финансовые файлы', '/settings?tab=synchronizations', 'Открыть синхронизации'),
}
Status = Literal['ok', 'warning', 'critical', 'unknown']


class SystemHealthCheckResponse(BaseModel):
    code: str
    label: str
    status: Status
    since: datetime | None
    checked_at: datetime | None
    detail: str
    href: str
    action: str


class SystemHealthResponse(BaseModel):
    checks: list[SystemHealthCheckResponse]


@dataclass(frozen=True)
class Observation:
    status: Status
    detail: str


def fresh(stamp, at, hours, label):
    if stamp is None:
        return Observation('warning', f'{label}: нет подтверждения.')
    age = at - stamp
    if age < timedelta(0):
        return Observation('unknown', f'{label}: время в будущем.')
    if age > timedelta(hours=hours):
        return Observation('warning', f'{label}: прошло больше {hours} ч.')
    return Observation('ok', f'{label}: в пределах {hours} ч.')


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('Expected ISO timestamp')
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError('Expected timezone')
    return utc(instant)


def latest_local_backup(directory):
    if not directory.exists():
        return None
    stamps = []
    for manifest in directory.iterdir():
        if not manifest.name.endswith('.dump.json'):
            continue
        dump = manifest.with_suffix('')
        try:
            record = json.loads(manifest.read_text(encoding='utf-8'))
            if (record['archive_readable'] is True and dump.stat().st_size == record['bytes']
                    and record['bytes'] > 0):
                stamps.append(timestamp(record['created_at']))
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            continue
    return max(stamps, default=None)


def latest_offsite(at):
    return max((when for when, _ in receipts(OFFSITE_BACKUP, 'verified', at - timedelta(days=7))), default=None)


def worker_active():
    result = subprocess.run(['systemctl', '--user', 'is-active', 'slimteam-worker.service'],
                            capture_output=True, text=True, timeout=5, check=False)
    state = result.stdout.strip()
    if result.returncode == 0 and state == 'active':
        return True
    if state in ('inactive', 'failed', 'deactivating'):
        return False
    return None


def disk(percent, warning, critical):
    if percent > critical:
        return Observation('critical', f'Занято {percent:.1f} % диска.')
    if percent > warning:
        return Observation('warning', f'Занято {percent:.1f} % диска.')
    return Observation('ok', f'Занято {percent:.1f} % диска.')


def onec(db, tenant, at, hours):
    snapshot = onec_stock.latest(db, tenant)
    if not snapshot:
        return Observation('unknown', 'Нет данных: успешный снимок 1С ещё не получен.')
    if snapshot.as_of > at.astimezone(onec_stock.MSK).date():
        return Observation('warning', 'Дата остатков в снимке 1С в будущем.')
    end = datetime.combine(snapshot.as_of + timedelta(days=1), time.min, tzinfo=onec_stock.MSK)
    return fresh(min(end, utc(snapshot.created_at)), at, hours, 'Снимок остатков 1С')


def marketplaces(db, tenant, at, hours):
    stmt = select(MarketplaceAccount.provider, MarketplaceStream.kind).join(
        MarketplaceAccount, and_(MarketplaceAccount.id == MarketplaceStream.account_id,
                                 MarketplaceAccount.tenant_id == MarketplaceStream.tenant_id)
    ).where(MarketplaceStream.tenant_id == tenant, MarketplaceStream.enabled.is_(True),
            MarketplaceStream.error_since < at - timedelta(hours=hours),
            MarketplaceStream.error.is_not(None))
    affected = sorted({f'{PROVIDERS.get(provider, "Площадка")} · {KINDS.get(kind, "поток")}'
                       for provider, kind in db.execute(stmt)})
    if affected:
        names = ', '.join(affected[:6])
        more = f' и ещё {len(affected) - 6}' if len(affected) > 6 else ''
        return Observation('warning', f'Ошибки дольше {hours} ч: {names}{more}.')
    if not db.scalar(select(MarketplaceStream.id).where(
            MarketplaceStream.tenant_id == tenant, MarketplaceStream.enabled.is_(True)).limit(1)):
        return Observation('unknown', 'Нет данных: расписания потоков не включены.')
    return Observation('ok', f'Ошибок дольше {hours} ч нет.')


def finance_sources(names, hours):
    """names: enabled linked files failing longer than hours; None when none are enabled."""
    if names is None:
        return Observation('unknown', 'Нет данных: связанные финансовые файлы не включены.')
    if names:
        return Observation('warning', f'Не загружаются дольше {hours} ч: {", ".join(f"«{name}»" for name in sorted(names))}.')
    return Observation('ok', f'Ошибок загрузки дольше {hours} ч нет.')


def nightly(path, at, hours):
    try:
        body = json.loads(path.read_text(encoding='utf-8'))
        if body['status'] == 'skipped':
            body = body.get('last_run')
        if body is None:
            return fresh(None, at, hours, 'Ночная проверка')
        stamp = timestamp(body['at'])
        status = body['status']
        if status not in ('ok', 'failed'):
            raise ValueError('Unexpected status')
    except FileNotFoundError:
        return fresh(None, at, hours, 'Ночная проверка')
    except (TypeError, KeyError, ValueError):
        return Observation('unknown', 'Отчёт ночной проверки не удалось прочитать.')
    if status == 'failed' and stamp <= at:
        return Observation('warning', 'Последняя ночная проверка завершилась с ошибкой.')
    return fresh(stamp, at, hours, 'Ночная проверка')


def queue(db, tenant, at, minutes, active):
    if active is False:
        return Observation('critical', 'Юнит воркера остановлен.')
    source = select(func.min(case(
        (QueueDelivery.state == 'retry', QueueDelivery.next_attempt_at), else_=OutboxEvent.created_at))
    ).select_from(OutboxEvent).outerjoin(QueueDelivery, and_(
        QueueDelivery.tenant_id == OutboxEvent.tenant_id, QueueDelivery.event_id == OutboxEvent.id
    )).where(
        OutboxEvent.tenant_id == tenant, OutboxEvent.processed_at.is_(None),
        or_(QueueDelivery.id.is_(None), QueueDelivery.state == 'pending',
            and_(QueueDelivery.state == 'retry', QueueDelivery.next_attempt_at <= at)),
    )
    earliest = db.scalar(source)
    if earliest and at - utc(earliest) > timedelta(minutes=minutes):
        return Observation('critical', f'В очереди есть событие, готовое к обработке больше {minutes} мин.')
    if active is None:
        return Observation('unknown', 'Очередь проверена. Статус юнита воркера недоступен.')
    return Observation('ok', f'Готовых к обработке событий старше {minutes} мин нет.')


def safely(check, detail):
    try:
        return check()
    except (OSError, subprocess.SubprocessError):
        return Observation('unknown', detail)


def host_inputs(at):
    root = Path(os.getenv('SLIMTEAM_DEV_DIR', Path.home() / 'Foodautoteam'))
    local = safely(lambda: latest_local_backup(root / 'artifacts/backups/postgresql'),
                   'Манифесты локальных копий недоступны воркеру.')
    offsite = safely(lambda: latest_offsite(at), 'Журнал внешнего бэкапа недоступен воркеру.')
    def disk_percent():
        usage = shutil.disk_usage(root)
        return 100 * (usage.total - usage.free) / usage.total
    used = safely(disk_percent, 'Использование диска недоступно воркеру.')
    active = safely(worker_active, 'Статус юнита воркера недоступен.')
    return root, local, offsite, used, active


def observations(db, tenant, at, host, finance_probe=None):
    root, local, offsite, used, active = host

    def threshold(key):
        return calc_settings.get(db, tenant, key)

    backup_hours = threshold('watch.backup_hours')
    extra = {}
    if finance_probe is not None:
        # The finance block owns linked files; the worker passes its probe in.
        hours = threshold('watch.stream_error_hours')
        extra['finance_sources'] = finance_sources(finance_probe(db, tenant, at - timedelta(hours=hours)), hours)
    return {
        'local_backup': local if isinstance(local, Observation) else fresh(local, at, backup_hours, 'Локальный бэкап'),
        'offsite_backup': offsite if isinstance(offsite, Observation) else fresh(offsite, at, backup_hours, 'Внешний бэкап'),
        'disk': used if isinstance(used, Observation) else disk(used, threshold('watch.disk_warning'), threshold('watch.disk_critical')),
        'onec': onec(db, tenant, at, threshold('sync.onec_stale_hours')),
        'marketplaces': marketplaces(db, tenant, at, threshold('watch.stream_error_hours')),
        'nightly': safely(lambda: nightly(root / 'artifacts/nightly/latest.json', at, threshold('watch.nightly_hours')),
                         'Файл ночной проверки недоступен воркеру.'),
        'queue': queue(db, tenant, at, threshold('watch.queue_minutes'), None if isinstance(active, Observation) else active),
        **extra,
    }


def emit(db, tenant, ref, title, at):
    notice = db.scalar(select(Notification).where(Notification.tenant_id == tenant, Notification.kind == NOTICE_KIND,
                                                  Notification.object_ref == ref, Notification.role == 'head'))
    # The inbox gives admins access to role notices and keeps receipts per person.
    if notice is None:
        db.add(Notification(tenant_id=tenant, kind=NOTICE_KIND, object_ref=ref, role='head',
                            title=title, last_event_at=at, created_at=at))
        return
    notice.title = title
    notice.resolved_at = notice.read_at = notice.read_by = None
    notice.event_count += 1
    notice.last_event_at = at


def update(db, tenant, states, known, at):
    """Store states and inbox notices; return the lines of new alerts and recoveries."""
    transitions = []
    lines = []
    for code, state in states.items():
        row = known.get(code)
        if row is None:
            row = SystemHealthCheck(tenant_id=tenant, code=code, status=state.status, since=at)
            db.add(row)
        elif row.status != state.status:
            transitions.append({'check': code, 'from': row.status, 'to': state.status})
            row.since = at
        row.status, row.detail, row.checked_at = state.status, state.detail, at
        label = CHECKS[code][0]
        if state.status in ('warning', 'critical'):
            if row.alerted_at is None or at - utc(row.alerted_at) >= ALERT_INTERVAL:
                emit(db, tenant, code, f'{label}: требуется внимание', at)
                lines.append(f'⚠️ {label}: {state.detail}')
                row.alerted_at = at
                transitions.append({'check': code, 'notice': 'alert'})
        elif state.status == 'ok' and row.alerted_at is not None:
            alert = db.scalar(select(Notification).where(Notification.tenant_id == tenant,
                Notification.kind == NOTICE_KIND, Notification.object_ref == code, Notification.role == 'head'))
            if alert:
                alert.resolved_at = at
            emit(db, tenant, code + ':recovered', f'{label}: восстановилось', at)
            lines.append(f'✅ {label}: восстановилось')
            row.alerted_at = None
            transitions.append({'check': code, 'notice': 'recovered'})
    if transitions:
        log(db, {'id': 'worker:system_health', 'tenant_id': tenant}, 'system.health_updated', {'changes': transitions})
    return lines


def alert_text(lines):
    origin = os.getenv('PLATFORM_PUBLIC_ORIGIN', 'https://platform.slimteam.ru').rstrip('/')
    if not origin.startswith(('https://', 'http://127.0.0.1:')):
        origin = 'https://platform.slimteam.ru'
    return '\n'.join(['Платформа: состояние системы', '', *lines, '', f'Подробнее: {origin}{SYSTEM_LINK}'])


def tick(engine, instant=None, tenant_ids=None, *, finance_probe=None, notify=None):
    """notify(tenant, text) -> int copies new alerts outside the inbox after commit.

    It runs once per alert episode and day like the inbox notice; a lost copy is
    repeated by the next daily alert, so there is no separate delivery queue."""
    at = utc(instant or now())
    with Session(engine) as db:
        if db.bind.dialect.name == 'postgresql':
            if not db.scalar(text('SELECT pg_try_advisory_xact_lock(734560394)')):
                return {'status': 'busy'}
        if tenant_ids is None:
            tenant_ids = set(db.scalars(select(LocalAccount.tenant_id).where(LocalAccount.active.is_(True)).distinct()))
            tenant_ids.update(db.scalars(select(MarketplaceAccount.tenant_id).distinct()))
        host = None
        checked = 0
        outgoing = {}
        for tenant in sorted(set(tenant_ids)):
            known = {row.code: row for row in db.scalars(select(SystemHealthCheck).where(
                SystemHealthCheck.tenant_id == tenant))}
            if known and at - max(utc(row.checked_at) for row in known.values()) < INTERVAL:
                continue
            if host is None:
                host = host_inputs(at)
            outgoing[tenant] = update(db, tenant, observations(db, tenant, at, host, finance_probe), known, at)
            checked += 1
        db.commit()
    sent = sum(notify(tenant, alert_text(lines)) for tenant, lines in outgoing.items() if lines) if notify else 0
    return {'checked': checked, 'status': 'complete' if checked else 'cooldown', 'notified': sent}


def view(db, tenant):
    known = {row.code: row for row in db.scalars(select(SystemHealthCheck).where(
        SystemHealthCheck.tenant_id == tenant))}
    checks = []
    for code, (label, href, action) in CHECKS.items():
        row = known.get(code)
        stale = row is not None and now() - utc(row.checked_at) > 2 * INTERVAL
        checks.append(SystemHealthCheckResponse(code=code, label=label, href=href, action=action,
            status=row.status if row and not stale else 'unknown', since=utc(row.since) if row and not stale else None,
            checked_at=utc(row.checked_at) if row else None,
            detail='Сторож не обновлял состояние больше 20 мин.' if stale else
                   row.detail if row else 'Нет данных: сторож ещё не выполнил проверку.'))
    return SystemHealthResponse(checks=checks)
