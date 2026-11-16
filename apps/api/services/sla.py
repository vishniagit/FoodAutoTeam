"""Elapsed SLA from a task's frozen working calendar, never current settings."""
from datetime import datetime, time, timedelta, timezone
from ..domains.business_calendar import CalendarSettings, calculate_deadline


def utc(value):
    """SQLite removes tzinfo; persisted datetimes are UTC by contract."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def calculate_work_elapsed(config, start_at, instant, horizon_days=366):
    validated = CalendarSettings(**config)
    if start_at.tzinfo is None or instant.tzinfo is None:
        raise ValueError('Расчёт рабочих минут требует часовой пояс')
    if not 1 <= horizon_days <= 366:
        raise ValueError('Горизонт должен быть от 1 до 366 дней')
    if instant <= start_at:
        return 0.0
    zone = timezone(timedelta(hours=3)) if validated.timezone == 'Europe/Moscow' else timezone.utc
    start, end = start_at.astimezone(zone), instant.astimezone(zone)
    if (end.date() - start.date()).days >= horizon_days:
        raise ValueError('Интервал выходит за горизонт расчёта рабочих минут')
    overrides = {day.date: day.working for day in validated.overrides}
    current, elapsed = start.date(), timedelta()
    while current <= end.date():
        if overrides.get(current, current.weekday() in validated.workweek):
            midnight = datetime.combine(current, time(), tzinfo=zone)
            opening = midnight + timedelta(minutes=validated.start_minute)
            closing = midnight + timedelta(minutes=validated.end_minute)
            elapsed += max(timedelta(), min(end, closing) - max(start, opening))
        current += timedelta(days=1)
    return elapsed.total_seconds() / 60


def halfway_reached(task, instant):
    if task.due_at is None: return False
    instant, due = utc(instant), utc(task.due_at)
    if task.status in ('done', 'cancelled') or instant >= due:
        return False
    snapshot = task.sla_snapshot or {}
    try:
        if {k: v for k, v in snapshot.items() if k != 'platform'}:
            if snapshot.get('basis') != 'business_minutes':
                return False
            minutes = snapshot['work_minutes']
            if type(minutes) is not int or not 1 <= minutes <= 100000:
                return False
            started = datetime.fromisoformat(snapshot['started_at'])
            # Reject malformed snapshots rather than silently replacing their basis.
            calculated = calculate_deadline(snapshot['calendar'], started, minutes)
            if calculated['due_at'] != due:
                return False
            return calculate_work_elapsed(snapshot['calendar'], started, instant) >= minutes / 2
        started = utc(task.created_at)
        return due > started and instant >= started + (due-started)/2
    except (ValueError, TypeError, KeyError, OverflowError):
        return False


def deadline_for_task(db, tenant, started, work_minutes=None):
    """Use the saved calendar or the offline Russian production preset."""
    from ..domains.business_calendar import calendar_for
    started = utc(started)
    config = calendar_for(db, tenant)
    if work_minutes is None:
        work_minutes = config['end_minute'] - config['start_minute']
    due = calculate_deadline(config, started, work_minutes)['due_at']
    return due, {'basis': 'business_minutes', 'work_minutes': work_minutes,
                 'calendar': config, 'started_at': started.isoformat(), 'due_at': due.isoformat()}


def workday_minutes(db, tenant):
    from ..domains.business_calendar import calendar_for
    config = calendar_for(db, tenant)
    return config['end_minute'] - config['start_minute']
