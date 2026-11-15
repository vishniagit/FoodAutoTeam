"""Shared PA1 read primitives; no connectors, refreshes or writes."""
import base64
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import func, select
from ..models import now
from ..report_models import FactSKUDay
from ..report_schemas import Query, ReportPeriod
from ..security import permissions
from . import reports_v3
from .money_v2 import per_session
from .calculation_center import whole_workspace

REDACTED = 'нет данных: нет права на финансы'
MISSING = 'нет данных: источник не загружен или неполон'
METRICS = ['revenue', 'units', 'average_price', 'margin', 'returns', 'returns_amount']


def authorize(user, permission):
    if permission not in permissions(user):
        raise HTTPException(403, 'Недостаточно прав')
    whole_workspace(user)


def measure(value=None, complete=True, reason=MISSING):
    return reports_v3.cell(value, complete, reason)


def redact(user, value, financial=True):
    return measure(None, False, REDACTED) if financial and 'finance.read' not in permissions(user) else value


def period(value='30d', db=None, user=None):
    # Inclusive dates. Rolling windows end at the last stored day, capped at
    # yesterday in Moscow. Explicit month/ISO intervals never shift silently.
    end = now().astimezone(ZoneInfo('Europe/Moscow')).date() - timedelta(days=1)
    try:
        if re.fullmatch(r'\d{1,3}d', value):
            if db is not None and user is not None:
                loaded = db.scalar(select(func.max(FactSKUDay.day)).where(FactSKUDay.tenant_id == user['tenant_id'], FactSKUDay.day <= end))
                if loaded: end = loaded
            days = int(value[:-1])
            if not 1 <= days <= 366: raise ValueError()
            start = end - timedelta(days=days-1)
        elif re.fullmatch(r'\d{4}-\d{2}', value):
            import calendar
            start = date.fromisoformat(value+'-01')
            end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        else:
            start, end = map(date.fromisoformat, value.split(':'))
        if start > end or (end-start).days > 365 or start.year < 2000 or end.year > 2100:
            raise ValueError()
        return ReportPeriod(since=start, until=end)
    except (TypeError, ValueError):
        raise HTTPException(422, 'Период: 30d, ГГГГ-ММ или ГГГГ-ММ-ДД:ГГГГ-ММ-ДД, до 366 дней') from None


@per_session
def aggregate(db, user, window, dimensions=(), provider='all', metrics=None, filters=None):
    # Authorization belongs to the screen. The shared report aggregation itself
    # is reused without inventing roles or elevating the actor.
    body = Query(metrics=metrics or METRICS, dimensions=list(dimensions), period=window,
                 filters={**(filters or {}), **({'provider': [provider]} if provider != 'all' else {})})
    rows, total = reports_v3.system_aggregate(db, user, body, window)
    for row in [*rows, total]:
        row['metrics'] = {key: redact(user, value, key in reports_v3.FINANCIAL or key in {'revenue_operational', 'returns_amount'})
                          for key, value in row['metrics'].items()}
    return rows, total['metrics']


def comparison(current, previous):
    delta, pct = {}, {}
    for key, cell in current.items():
        old = previous.get(key) if previous else None
        a, b = cell['value'], old['value'] if old else None
        diff = Decimal(a)-Decimal(b) if a is not None and b is not None else None
        delta[key] = measure(diff, diff is not None)
        pct[key] = measure((diff*100/abs(Decimal(b))).quantize(Decimal('.01')) if diff is not None and Decimal(b) else None,
                           reason='нет данных: нулевая база или неполный период')
    return dict(current=current, previous=previous, delta=delta, delta_pct=pct)


def cursor_scope(user, kind, filters):
    return sha256(json.dumps([user['tenant_id'], user['id'], sorted(user['roles']), sorted(permissions(user)), kind, filters],
                             sort_keys=True, default=str).encode()).hexdigest()


def encode_cursor(scope, key):
    return base64.urlsafe_b64encode(json.dumps({'scope': scope, 'key': key}, default=str).encode()).decode().rstrip('=')


def decode_cursor(value, scope):
    if value is None: return None
    try:
        data = json.loads(base64.b64decode(value+'='*(-len(value)%4), altchars=b'-_', validate=True))
        if data['scope'] != scope or not isinstance(data['key'], list): raise ValueError()
        return data['key']
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, 'Курсор не подходит к фильтрам или пользователю') from None
