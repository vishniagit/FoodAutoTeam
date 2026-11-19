"""Personal task digest and mention delivery via the existing Telegram bot.

The domain transaction only queues messages. A committed sending claim avoids
blind retries after an ambiguous transport failure. Transport is injectable.
"""
from datetime import datetime, time, timedelta, timezone
from html import escape
import os
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session
from ..models import Audit, Task, TaskApproval, TaskTelegramDelivery as Delivery, now
from ..platform_models import PlatformUserPrefs as Prefs
from ..workspace_models import Employee
from ..security import effective_roles
from . import telegram_report as tg, telegram_report_settings as config, telegram_report_bot as bot
from .task_mentions import employee_actor
from .task_visibility import COMMITTEE_LAUNCH_SOURCE_PREFIX, query_visible_tasks
from .tasks_v2 import ZONE
from .sla import utc
from .audit import log
from .team_assignment import lock_team

DEFAULT = {'version': 0, 'digest_enabled': False, 'mentions_enabled': True, 'daily_minute': 540}


def personal(db, tenant, subject):
    row = db.get(Prefs, (tenant, 'task-telegram:'+subject))
    return {**DEFAULT, **(row.prefs if row else {})}


def global_policy(db, tenant):
    row = db.get(Prefs, (tenant, 'task-telegram:global'))
    return {'enabled': False, 'version': 0, **(row.prefs if row else {})}


def binding(db, tenant, subject):
    if not config.connection(tenant)['ready']: return None
    row = bot.subject_binding(db, tenant, subject)
    return row if bot.binding_active(row) else None


def settings(db, user):
    global_ = global_policy(db, user['tenant_id'])
    current = binding(db, user['tenant_id'], user['id'])
    return {**personal(db, user['tenant_id'], user['id']), 'global_enabled': global_['enabled'],
        'global_version': global_['version'], 'can_admin': 'admin' in effective_roles(user),
        'linked': current is not None, 'link_ready': bot.menu_enabled() and config.connection(user['tenant_id'])['ready'],
        'expires_at': current.snapshot['expires_at'] if current else None,
        'preview': build_text(db, user, now()), 'timezone': 'Europe/Moscow'}


def save_settings(db, user, body):
    lock_team(db, user['tenant_id'])
    previous = personal(db, user['tenant_id'], user['id'])
    if body.version != previous['version']: raise HTTPException(409, 'Настройки изменились. Обновите страницу')
    if body.global_enabled is not None:
        if 'admin' not in effective_roles(user): raise HTTPException(403, 'Общий выключатель доступен администратору')
        policy = global_policy(db, user['tenant_id'])
        if body.global_version != policy['version']: raise HTTPException(409, 'Общий выключатель изменился')
        put(db, user['tenant_id'], 'global', {'enabled': body.global_enabled, 'version': policy['version']+1})
    value = {k: getattr(body, k) for k in ('digest_enabled', 'mentions_enabled', 'daily_minute')}
    value['version'] = previous['version']+1
    put(db, user['tenant_id'], user['id'], value)
    log(db, user, 'task.telegram_settings_changed', {**value, 'global_enabled': body.global_enabled})
    db.flush()
    return settings(db, user)


def put(db, tenant, subject, value):
    row = db.get(Prefs, (tenant, 'task-telegram:'+subject))
    if row is None:
        row = Prefs(tenant_id=tenant, subject='task-telegram:'+subject); db.add(row)
    row.prefs = value


def issue_link(db, user):
    import secrets
    from hashlib import sha256
    person = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id']))
    actor = employee_actor(db, person) if person else None
    if not actor or user.get('demo') or not user['id'].startswith('local:'):
        raise HTTPException(403, 'Для привязки нужен активный личный профиль сотрудника')
    if not bot.menu_enabled() or not config.connection(user['tenant_id'])['ready']:
        raise HTTPException(409, 'Серверный бот ещё не подключён')
    config.lock_tenant(db, user['tenant_id'])
    code = secrets.token_urlsafe(24)
    expires = now()+timedelta(seconds=bot.LINK_SECONDS)
    row = bot.write(db, user['tenant_id'], bot.LINK, {'subject': user['id'], 'roles': actor['roles'],
        'permissions': [], 'scope': 'tasks', 'token_hash': sha256(code.encode()).hexdigest(),
        'expires_at': expires.isoformat(), 'issued_at': now().isoformat()}, actor=user['id'])
    log(db, user, 'task.telegram_link_issued', {'id': row.id, 'expires_at': expires.isoformat()})
    return {'command': '/link '+code, 'expires_at': expires}


def revoke_link(db, user):
    if config.connection(user['tenant_id'])['ready']:
        config.lock_tenant(db, user['tenant_id'])
        current = bot.subject_binding(db, user['tenant_id'], user['id'])
        if current:
            bot.write(db, user['tenant_id'], bot.BINDING, {**{k: v for k, v in current.snapshot.items() if k not in ('bot','sequence')}, 'active': False}, actor=user['id'])
        bot.write(db, user['tenant_id'], bot.LINK, {'subject': user['id'], 'roles': [], 'permissions': [], 'token_hash': None,
            'expires_at': now().isoformat(), 'issued_at': now().isoformat(), 'revoked': True}, actor=user['id'])
    log(db, user, 'task.telegram_link_revoked', {})


def telegram_tasks(actor):
    return query_visible_tasks(actor).where(~Task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX, autoescape=True))


def build_text(db, actor, at):
    local = utc(at).astimezone(ZONE)
    start = datetime.combine(local.date(), time(), ZONE).astimezone(timezone.utc)
    end = start+timedelta(days=1)
    own = select(Employee.id).where(Employee.tenant_id == actor['tenant_id'], Employee.subject == actor['id'], Employee.active.is_(True))
    visible = telegram_tasks(actor)
    active = visible.where(Task.assignee_id.in_(own), Task.status.not_in(('done','cancelled')))
    pending = select(TaskApproval.id).where(TaskApproval.tenant_id == actor['tenant_id'], TaskApproval.task_id == Task.id,
        TaskApproval.status == 'pending', or_(TaskApproval.approver_user_id == actor['id'], TaskApproval.approver_role.in_(effective_roles(actor)))).exists()
    assigned = select(Audit.detail['id'].as_string()).where(Audit.tenant_id == actor['tenant_id'],
        Audit.action.in_(('task.assigned','task.created')), Audit.created_at >= utc(at)-timedelta(days=1), Audit.created_at <= utc(at))
    blocks = [('Просроченные', active.where(Task.due_at < start)),
              ('На сегодня', active.where(Task.due_at >= start, Task.due_at < end)),
              ('Ждут моего решения', visible.where(pending)),
              ('Новые назначения за сутки', active.where(or_(Task.id.in_(assigned), (Task.created_at >= utc(at)-timedelta(days=1)) & (Task.created_at <= utc(at)))))]
    parts = ['Мой день · '+local.strftime('%d.%m.%Y')]
    for title, query in blocks:
        rows = list(db.scalars(query.order_by(Task.due_at.asc().nullslast(), Task.id).limit(6)))
        lines = ['• '+escape(t.title[:100]) for t in rows[:5]]
        if len(rows) > 5: lines[-1] += ' …'
        parts.append(escape(title)+'\n'+('\n'.join(lines) if lines else 'Нет задач'))
    origin = os.getenv('PLATFORM_PUBLIC_ORIGIN', 'https://platform.slimteam.ru').rstrip('/')
    if not origin.startswith(('https://', 'http://127.0.0.1:')): origin = 'https://platform.slimteam.ru'
    parts.append('<a href="'+escape(origin+'/tasks', quote=True)+'">Открыть в платформе</a>')
    return '\n\n'.join(parts)


def enqueue_mention(db, task, person, comment_id):
    if task.source.startswith(COMMITTEE_LAUNCH_SOURCE_PREFIX): return
    if not global_policy(db, task.tenant_id)['enabled'] or not personal(db, task.tenant_id, person.subject)['mentions_enabled']: return
    if not binding(db, task.tenant_id, person.subject): return
    db.add(Delivery(tenant_id=task.tenant_id, subject=person.subject, kind='mention', window_key=comment_id,
        task_id=task.id, text='Вас упомянули в задаче: '+escape(task.title)+'\n<a href="https://platform.slimteam.ru/tasks/'+escape(task.id, quote=True)+'">Открыть в платформе</a>'))


def scan(db, at):
    from ..domains.business_calendar import calendar_for
    from .calendar_presets import working_day
    created = 0
    tenants = list(db.scalars(select(Prefs.tenant_id).where(Prefs.subject == 'task-telegram:global')))
    for tenant in tenants:
        if not global_policy(db, tenant)['enabled']: continue
        local = utc(at).astimezone(ZONE)
        if not working_day(calendar_for(db, tenant), local.date()): continue
        lock_team(db, tenant)
        for person in db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.active.is_(True), Employee.subject.is_not(None))):
            pref = personal(db, tenant, person.subject)
            if not pref['digest_enabled'] or local.hour*60+local.minute < pref['daily_minute']: continue
            actor = employee_actor(db, person)
            if not actor or not binding(db, tenant, person.subject): continue
            key = local.date().isoformat()
            if db.scalar(select(Delivery.id).where(Delivery.tenant_id == tenant, Delivery.subject == person.subject, Delivery.kind == 'digest', Delivery.window_key == key)): continue
            db.add(Delivery(tenant_id=tenant, subject=person.subject, kind='digest', window_key=key, text=build_text(db, actor, at)))
            log(db, actor, 'task.digest_queued', {'date': key})
            db.flush(); created += 1
    return created


def dispatch(engine, *, transport=None, at=None):
    at = utc(at or now())
    transport = transport or tg.call
    sent = 0
    with Session(engine) as db:
        scan(db, at); db.commit()
        ids = list(db.scalars(select(Delivery.id).where(Delivery.state == 'pending').order_by(Delivery.created_at, Delivery.id).limit(100)))
    for identity in ids:
        with Session(engine) as db:
            row = db.get(Delivery, identity)
            person = db.scalar(select(Employee).where(Employee.tenant_id == row.tenant_id, Employee.subject == row.subject))
            actor = employee_actor(db, person) if person else None
            pref = personal(db, row.tenant_id, row.subject)
            current = binding(db, row.tenant_id, row.subject) if global_policy(db, row.tenant_id)['enabled'] else None
            valid = actor and current and pref['digest_enabled' if row.kind == 'digest' else 'mentions_enabled']
            if valid and row.task_id: valid = db.scalar(telegram_tasks(actor).where(Task.id == row.task_id)) is not None
            if valid and row.kind == 'digest':
                from ..domains.business_calendar import calendar_for
                from .calendar_presets import working_day
                valid = row.window_key == at.astimezone(ZONE).date().isoformat() and working_day(calendar_for(db, row.tenant_id), at.astimezone(ZONE).date())
            changed = db.execute(update(Delivery).where(Delivery.id == identity, Delivery.state == 'pending').values(state='sending' if valid else 'cancelled'))
            if changed.rowcount == 1:
                log(db, actor or {'id': 'system:task-telegram', 'tenant_id': row.tenant_id},
                    'task.telegram_delivery_claimed', {'id': identity, 'state': 'sending' if valid else 'cancelled'})
            db.commit()
            if changed.rowcount != 1 or not valid: continue
            # Rebuild the digest immediately before transport; stale queued
            # snapshots never retain titles after permission revocation.
            message = build_text(db, actor, at) if row.kind == 'digest' else row.text
            try:
                transport(config.secret_values()['TELEGRAM_BOT_TOKEN'], 'sendMessage', {'chat_id': current.snapshot['chat'],
                    'text': message, 'parse_mode': 'HTML', 'link_preview_options': {'is_disabled': True}})
                row.state = 'sent'; sent += 1
            except Exception:
                row.state = 'uncertain'
            log(db, actor, 'task.telegram_delivery', {'id': identity, 'kind': row.kind, 'state': row.state})
            db.commit()
    return {'sent': sent}
