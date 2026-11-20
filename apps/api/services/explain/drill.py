"""Shared projection of grouped inputs into the existing explanation contract."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from fastapi import HTTPException

from .. import attention_rules
from ...models import now
from ...security import permissions
from ..queue_health import utc
from .common import bad, decimal, gap, percent, response, take_path, term
from .contracts import ExplainBreakdown, ExplainContributor, ExplainRow, ExplainRows, LinkNote

TOTAL = object()
LABELS = {
    'warehouse': 'Склады', 'supplier': 'Поставщики', 'category': 'Категории',
    'sku': 'Товары', 'day': 'Дни', 'provider': 'Площадки', 'campaign': 'Кампании',
    'offer': 'Офферы', 'idea': 'Идеи', 'criterion': 'Критерии', 'article': 'Статьи',
    'account': 'Счета', 'scenario': 'Сценарии и нормы', 'movement': 'Движения',
}


@dataclass
class Entry:
    coordinates: tuple
    row: ExplainRow
    attention: object = None
    basis: dict = field(default_factory=dict)


def entry(coordinates, key, label, value, source, *, day=None, href=None, attention=None, basis=None):
    return Entry(tuple(coordinates), ExplainRow(key=str(key), label=label, value=decimal(value),
                 source=source, day=day, href=href), attention, basis or {})


def choose(body, name, choices, default):
    value = body.filters.get(name, default)
    if not isinstance(value, str) or value not in choices:
        bad()
    return value


def identity(body, name, required=False):
    value = body.filters.get(name)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value or len(value) > 256:
        bad()
    return value


def hidden(body, label, unit='₽'):
    take_path(body.path, [])
    return response(body, label, unit, None, hidden=True, gaps=[gap('Нет права на финансовые данные')])


def financial(user):
    return 'finance.read' in permissions(user)


def stamp(value):
    if value is None:
        return None
    from datetime import datetime, time, timezone
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        value = datetime.combine(value, time.min, tzinfo=timezone.utc)
    return utc(value)


def freshness(settings, kind, value, *, failed=False):
    at = stamp(value)
    if at is None and not failed:
        return None
    age = Decimal(str(max(0, (utc(now()) - at).total_seconds()) / 86400)).quantize(Decimal('.01')) if at else 0
    return attention_rules.evaluate(settings, 'stale', age, target=settings.freshness_days[kind], failed=failed)


def note(label, href=None, updated_at=None):
    return LinkNote(text=label, href=href, updated_at=stamp(updated_at))


def mark(row, warning):
    if warning:
        row['attention'] = warning.model_dump(mode='json')
    return row


def strongest(warnings):
    return max((warning for warning in warnings if warning), key=lambda warning: warning.level == 'critical', default=None)


def total(records):
    known = [r.row.value for r in records if r.row.value is not None]
    return sum(known, Decimal(0)) if known else None


def path_response(body, label, unit, levels, records, *, value=TOTAL, aggregate=total,
                  formula=None, href=None, notes=(), gaps=(), warning=None, additive=True, leaf=None):
    requested = take_path(body.path, levels)
    breadcrumbs = []
    for index, key in enumerate(requested):
        records = [r for r in records if r.coordinates[index][0] == key]
        if not records:
            raise HTTPException(404, 'Строка расчёта не найдена')
        breadcrumbs.append(records[0].coordinates[index][1])
    depth = len(requested)
    result = aggregate(records) if depth or value is TOTAL else decimal(value)
    breakdown = rows = None
    if depth < len(levels) and records:
        dimension = levels[depth]
        grouped = defaultdict(list)
        for record in records:
            grouped[record.coordinates[depth][0]].append(record)
        contributors = []
        for key, group in grouped.items():
            title = group[0].coordinates[depth][1]
            amount = aggregate(group)
            contributors.append(ExplainContributor(key=key, label=title, value=amount,
                share=percent(amount, result) if additive else None,
                attention=strongest(r.attention for r in group)))
        known = [r.value for r in contributors if r.value is not None]
        reconciled = sum(known, Decimal(0)) == result if additive and known and result is not None else None
        breakdown = ExplainBreakdown(dimension=dimension, label=LABELS[dimension], items=contributors, reconciled=reconciled)
    else:
        values = leaf(records, result) if leaf else [r.row for r in records]
        rows = ExplainRows(items=values[:50], total=len(values), href=href)
    missing = sum(r.row.value is None for r in records)
    notices = list(gaps)
    if result is None and not notices:
        notices.append(gap('Нет данных для выбранного показателя', href))
    if missing:
        notices.append(gap(f'Позиции без определённого значения: {missing}', href))
    terms = formula(records, result, depth) if formula else [term('Сумма по дням' if levels and levels[-1] == 'day' else label, result)]
    signal = warning if not depth and warning else strongest(r.attention for r in records)
    return response(body, label, unit, result, breadcrumbs=breadcrumbs, formula=terms, breakdown=breakdown,
                    rows=rows, gaps=notices, freshness=list(notes), attention=[signal] if signal else [])


def dated_key(value):
    return str(value), date.fromisoformat(str(value)).strftime('%d.%m.%Y')
