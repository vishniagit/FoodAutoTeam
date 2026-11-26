"""Attention projections shared by the screen and its explanation."""
from datetime import datetime, timedelta
from decimal import Decimal

from . import attention_rules as rules, sla

TRANSIENT_ERROR = timedelta(hours=6)

ERRORS = {'failed', 'verify_failed', 'error', 'dead'}


def strongest(signals):
    return max((signal for signal in signals if signal), key=lambda signal: signal.level == 'critical', default=None)


def error(settings, status):
    return rules.evaluate(settings, 'processing_error', 1) if status in ERRORS else None


def deadline(settings, item, instant, calendar):
    due = item.get('due_at')
    if not due or item['status'] in ('done', 'cancelled'):
        return None
    due = sla.utc(datetime.fromisoformat(due) if isinstance(due, str) else due)
    if due < instant:
        actual = max(Decimal('.01'), Decimal((instant - due).total_seconds() / 86400).quantize(Decimal('.01')))
    elif due - instant <= timedelta(days=30):
        minutes = sla.calculate_work_elapsed(calendar, instant, due)
        actual = -Decimal(str(minutes)) / (calendar['end_minute'] - calendar['start_minute'])
    else:
        return None
    signal = rules.evaluate(settings, 'task_deadline', actual)
    return signal.model_copy(update={'actual': actual.quantize(Decimal('.01'))}) if signal else None


def task_marker(db, user, settings):
    from ..domains.business_calendar import calendar_for
    from ..models import now
    from sqlalchemy import inspect
    from ..calendar_models import BusinessCalendar

    has_calendar = (db.get_bind().dialect.name != 'sqlite' or
                    inspect(db.connection()).has_table(BusinessCalendar.__tablename__))
    if has_calendar:
        calendar = calendar_for(db, user['tenant_id'])
    else:
        from ..domains.business_calendar import presentation
        calendar = presentation(None)
    instant = now()
    return lambda item: deadline(settings, item, instant, calendar)


def content(settings, row):
    issues = row['issues']
    failed = error(settings, row['status']) or error(settings, 'error' if any(i['code'] in ('p7_error', 'validation') for i in issues) else None)
    missing = sum(i['code'].startswith('no_') for i in issues)
    return failed or rules.evaluate(settings, 'content_missing', missing)


def feedback(settings, row, instant):
    failed = error(settings, row['status'])
    from .platform_feedback import OPEN
    if failed or row['answered'] or row['status'] not in OPEN:
        return failed
    age = Decimal(str((instant - sla.utc(row['created_at'])).total_seconds() / 86400))
    threshold = settings.rules['feedback_unanswered']
    if row.get('overdue') and row.get('deadline') and threshold.enabled and threshold.critical is not None:
        delay = Decimal(str((instant - sla.utc(row['deadline'])).total_seconds() / 86400))
        return rules.AttentionSignal(level='critical', rule='feedback_unanswered', threshold=0,
                                     actual=max(Decimal('.01'), delay.quantize(Decimal('.01'))),
                                     text='Срок ответа площадки истёк')
    signal = rules.evaluate(settings, 'feedback_unanswered', age)
    return signal.model_copy(update={'actual': age.quantize(Decimal('.01'))}) if signal else None


def sync(settings, row, instant):
    if row['state'] in ('off', 'unsupported') or row.get('waiting'):
        return None
    updated = row['last_success_at']
    norm = settings.freshness_days.get(row['kind'], settings.freshness_days['synchronizations'])
    if isinstance(updated, str):
        updated = datetime.fromisoformat(updated)
    age = (instant - sla.utc(updated)).total_seconds() / 86400 if updated else 0
    # One failed attempt (network, rate limit) is retried by the worker; while the data is
    # younger than TRANSIENT_ERROR it is not «устарел или синхронизация упала».
    erred = row['state'] == 'error' or bool(row.get('error'))
    failed = erred and (not updated or age >= TRANSIENT_ERROR.total_seconds() / 86400)
    return rules.evaluate(settings, 'stale', round(age, 3), target=norm, failed=failed)


def sales_signal(settings, signal):
    """A recorded risk retains the policy target and uses visible evidence only."""
    kind = signal['kind']
    if signal['state'] != 'risk':
        return None
    if kind == 'advertising_drr' and signal.get('days'):
        return rules.evaluate(settings, 'drr', min(Decimal(day['drr_pct']) for day in signal['days']),
                              target=signal.get('max_drr_pct'))
    if kind == 'stock_coverage':
        return rules.evaluate(settings, 'stock', signal.get('cover_days'), target=signal.get('lead_days'))
    if kind == 'stock_overstock' and settings.rules['stock'].enabled:
        actual, target = signal.get('cover_days'), signal.get('overstock_days')
        if actual is not None and target is not None and Decimal(actual) > Decimal(target):
            return rules.AttentionSignal(level='serious', rule='stock', threshold=target, actual=actual,
                                         text='Покрытие зарегистрированным запасом превышает норму')
    return None
