from decimal import Decimal
from urllib.parse import urlencode

from fastapi import HTTPException

from .contracts import ExplainResponse, FormulaTerm, LinkNote

PROVIDERS = {'wb': 'Wildberries', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет', 'all': 'Все площадки'}
DIMENSIONS = {'provider': 'Площадка', 'category': 'Категория', 'sku': 'SKU', 'day': 'День',
              'article': 'Статья', 'counterparty': 'Контрагент', 'basis': 'Основание',
              'account': 'Счёт', 'month': 'Месяц', 'movement': 'Движение'}


def bad(message='Неизвестная метрика или путь'):
    raise HTTPException(422, message)


def decimal(value):
    return Decimal(str(value)) if value is not None else None


def delta(value, previous):
    return value - previous if value is not None and previous is not None else None


def percent(value, total):
    return (value * 100 / abs(total)).quantize(Decimal('.01')) if value is not None and total else None


def link(route, **filters):
    return route + ('?' + urlencode({k: v for k, v in filters.items() if v is not None}) if filters else '')


def keys(body, allowed):
    if set(body.filters) - set(allowed):
        bad('Неизвестный фильтр')


def take_path(path, levels):
    if len(path) > len(levels) or any(step.dimension != dimension for step, dimension in zip(path, levels)):
        bad()
    return [step.key for step in path]


def response(body, label, unit, value, *, previous=None, previous_period=None, **kw):
    value, previous = decimal(value), decimal(previous)
    change = delta(value, previous)
    return ExplainResponse(label=label, unit=unit, value=value, period=body.period,
                           previous=previous, previous_period=previous_period,
                           delta=change, delta_percent=percent(change, previous), **kw)


def term(label, value, operator='+', unit=None):
    return FormulaTerm(label=label, value=decimal(value), operator=operator, unit=unit)


def gap(text, href=None):
    return LinkNote(text=text, href=href)


def month(body):
    from .. import pnl
    month_key = body.period.since.strftime('%Y-%m')
    if pnl.month_dates(month_key) != (body.period.since, body.period.until):
        bad('Для этой метрики выберите календарный месяц')
    return month_key
