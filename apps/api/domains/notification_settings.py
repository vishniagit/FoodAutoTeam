"""Personal presentation preferences; delivery and role acknowledgements stay unchanged."""
from datetime import timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from ..models import Notification, now
from ..notification_models import NotificationPreference
from ..security import db_session, require
from ..services.audit import log
from .notifications import visible_query

router = APIRouter(prefix='/notification-settings', tags=['notification-settings'])
KINDS = ['approval.waiting', 'approval.result', 'task.overdue', 'task.escalation', 'task.halfway', 'event', 'system.health']
Kind = Literal['approval.waiting', 'approval.result', 'task.overdue', 'task.escalation', 'task.halfway', 'event', 'system.health']


class Settings(BaseModel):
    version: int = Field(ge=0)
    enabled: bool = True
    kinds: list[Kind] = Field(default_factory=lambda: list(KINDS), max_length=len(KINDS))
    timezone: Literal['Europe/Moscow', 'UTC'] = 'Europe/Moscow'
    quiet_start: int | None = Field(default=None, ge=0, le=1439)
    quiet_end: int | None = Field(default=None, ge=0, le=1439)

    @model_validator(mode='after')
    def interval(self):
        if (self.quiet_start is None) != (self.quiet_end is None):
            raise ValueError('Укажите обе границы тихого времени')
        if self.quiet_start is not None and self.quiet_start == self.quiet_end:
            raise ValueError('Начало и конец тихого времени должны отличаться')
        if len(self.kinds) != len(set(self.kinds)):
            raise ValueError('Категории не должны повторяться')
        return self


def owned(db, user):
    return db.scalar(select(NotificationPreference).where(
        NotificationPreference.tenant_id == user['tenant_id'], NotificationPreference.subject == user['id']))


def presentation(row):
    if row is None:
        return Settings(version=0).model_dump()
    return {key: getattr(row, key) for key in Settings.model_fields}


def quiet_at(settings, instant):
    start, end = settings['quiet_start'], settings['quiet_end']
    if start is None:
        return False
    zone = timezone(timedelta(hours=3)) if settings['timezone'] == 'Europe/Moscow' else timezone.utc
    instant = instant.replace(tzinfo=timezone.utc) if instant.tzinfo is None else instant
    local = instant.astimezone(zone)
    minute = local.hour * 60 + local.minute
    return start <= minute < end if start < end else minute >= start or minute < end


def important(kind):
    # Unknown future categories default to mandatory visibility, including safety.
    return kind.startswith('approval.') or kind == 'task.escalation' or kind not in KINDS


@router.get('')
def get_settings(response: Response, user=Depends(require('notifications.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return presentation(owned(db, user))


@router.put('')
def save_settings(body: Settings, response: Response, user=Depends(require('notifications.read')), db=Depends(db_session)):
    row = owned(db, user)
    values = body.model_dump(exclude={'version'})
    if row is None:
        if body.version != 0:
            raise HTTPException(409, 'Настройки изменились; обновите страницу')
        row = NotificationPreference(tenant_id=user['tenant_id'], subject=user['id'], version=1, **values)
        db.add(row)
    else:
        result = db.execute(update(NotificationPreference).where(
            NotificationPreference.id == row.id, NotificationPreference.tenant_id == user['tenant_id'],
            NotificationPreference.subject == user['id'], NotificationPreference.version == body.version
        ).values(**values, version=body.version + 1), execution_options={'synchronize_session': False})
        if not result.rowcount:
            raise HTTPException(409, 'Настройки изменились; обновите страницу')
    log(db, user, 'notification.preferences_updated', {'version': body.version + 1, 'enabled': body.enabled})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Настройки уже созданы; обновите страницу')
    db.refresh(row)
    response.headers['Cache-Control'] = 'no-store'
    return presentation(row)


@router.get('/digest')
def digest(response: Response, days: int = Query(default=30, ge=1, le=90),
           user=Depends(require('notifications.read')), db=Depends(db_session)):
    settings = presentation(owned(db, user))
    instant = now()
    quiet = quiet_at(settings, instant)
    pending_query = visible_query(user).where(Notification.resolved_at.is_(None))
    grouped = db.execute(pending_query.with_only_columns(
        Notification.kind, Notification.role, func.count(Notification.id),
        func.count(Notification.read_at)).group_by(Notification.kind, Notification.role)).all()

    def eligible(kind):
        return important(kind) or (settings['enabled'] and kind in settings['kinds'] and not quiet)

    total, unread, highlighted = 0, 0, 0
    by_kind, by_role = {}, {}
    for kind, role, count, read_count in grouped:
        remaining = count - read_count
        total += count; unread += remaining
        if eligible(kind): highlighted += remaining
        for target, key in ((by_kind, kind), (by_role, role)):
            group = target.setdefault(key, {'unresolved': 0, 'unread': 0})
            group['unresolved'] += count; group['unread'] += remaining
    rows = db.scalars(pending_query.order_by(Notification.created_at.desc(), Notification.id).limit(100)).all()
    recent = db.scalar(visible_query(user).with_only_columns(func.count(Notification.id)).where(
        Notification.created_at >= instant - timedelta(days=days), Notification.created_at <= instant))
    response.headers['Cache-Control'] = 'no-store'
    return {
        'as_of': instant.isoformat(), 'days': days, 'recent_count': recent,
        'quiet_now': quiet, 'settings': settings,
        'summary': {'unresolved': total, 'unread': unread, 'highlighted_unread': highlighted},
        'by_kind': [{'kind': k, **v} for k, v in sorted(by_kind.items())],
        'by_role': [{'role': k, **v} for k, v in sorted(by_role.items())],
        'rows': [{**{key: getattr(n, key) for key in ('id', 'kind', 'role', 'title', 'event_count', 'created_at', 'read_at')},
                  'mandatory': important(n.kind), 'highlighted': eligible(n.kind) and n.read_at is None} for n in rows],
        'truncated': total > len(rows),
        'limitations': {'delivery_affected': False, 'external_messages': False, 'role_shared_read_state': True},
    }
