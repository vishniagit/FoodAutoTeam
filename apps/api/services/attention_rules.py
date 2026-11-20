"""Organization thresholds shared by screen projections and explanations."""
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import inspect, select, update
from sqlalchemy.exc import IntegrityError
from ..platform_models import AttentionSettings
from ..security import effective_roles, permissions
from .audit import log

Rule = Literal['profit', 'sales_drop', 'stock', 'returns', 'drr', 'budget', 'expense_review', 'price', 'stale']
Level = Literal['critical', 'serious']


class AttentionSignal(BaseModel):
    level: Level
    rule: Rule
    threshold: Decimal
    actual: Decimal
    text: str


class Threshold(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = True
    serious: Decimal | None = Field(None, ge=-100000, le=100000)
    critical: Decimal | None = Field(None, ge=-100000, le=100000)


class Thresholds(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    rules: dict[Rule, Threshold]

    @model_validator(mode='after')
    def valid_rules(self):
        for rule, value in self.rules.items():
            if value.serious is not None and value.critical is not None:
                low = rule in LOW
                if (value.critical > value.serious if low else value.critical < value.serious):
                    raise ValueError('Критический порог должен быть строже серьёзного')
        return self


class ThresholdView(Thresholds):
    can_write: bool


# Relative rules use the target as a baseline: stock in days, price and profit
# as differences, returns and DRR as multiples. Other rules use the stated unit.
DEFAULTS = {
    'profit': Threshold(serious=0, critical=0),
    'sales_drop': Threshold(serious=-20, critical=-40),
    'stock': Threshold(serious=0, critical=0),
    'returns': Threshold(serious='1.5'),
    'drr': Threshold(serious=1, critical='1.5'),
    'budget': Threshold(serious=90, critical=100),
    'expense_review': Threshold(serious=7),
    'price': Threshold(critical=0),
    'stale': Threshold(critical=0),
}
LABELS = {
    'profit': 'Убыток или маржа ниже цели', 'sales_drop': 'Падение продаж, %',
    'stock': 'Недостаточный остаток', 'returns': 'Доля возвратов выше среднего',
    'drr': 'ДРР выше цели', 'budget': 'Исполнение бюджета, %',
    'expense_review': 'Расход без статьи или на проверке, дней',
    'price': 'Цена ниже минимума', 'stale': 'Источник устарел или синхронизация упала',
}
LOW = {'profit', 'sales_drop', 'stock', 'price'}


def read(db, user):
    # Lightweight SQLite fixtures may intentionally create only source tables.
    exists = db.get_bind().dialect.name != 'sqlite' or inspect(db.connection()).has_table(AttentionSettings.__tablename__)
    row = db.get(AttentionSettings, user['tenant_id']) if exists else None
    settings = {**DEFAULTS, **{key: Threshold.model_validate(value) for key, value in (row.rules if row else {}).items()}}
    return Thresholds(version=row.version if row else 0, rules=settings)


def can_write(user):
    return 'attention.write' in permissions(user) and bool(effective_roles(user) & {'admin', 'head'})


def save(db, user, body):
    if not can_write(user):
        raise HTTPException(403, 'Пороги меняют руководитель и администратор')
    before = read(db, user)
    if body.version != before.version:
        raise HTTPException(409, 'Пороги изменились. Обновите страницу')
    updated = Thresholds(version=before.version + 1, rules={**before.rules, **body.rules})
    rules = updated.model_dump(mode='json')['rules']
    tenant = user['tenant_id']
    try:
        if before.version == 0:
            db.add(AttentionSettings(tenant_id=tenant, version=1, rules=rules))
            db.flush()
        else:
            changed = db.execute(update(AttentionSettings).where(
                AttentionSettings.tenant_id == tenant, AttentionSettings.version == before.version
            ).values(version=updated.version, rules=rules))
            if not changed.rowcount:
                raise HTTPException(409, 'Пороги изменились. Обновите страницу')
        log(db, user, 'attention.thresholds_updated', {
            'before': before.model_dump(mode='json'), 'after': updated.model_dump(mode='json'),
        })
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Пороги изменились. Обновите страницу') from None
    return updated


def evaluate(settings, rule, actual, *, target=None, loss=None, unavailable=False, failed=False):
    if unavailable or actual is None:
        return None
    config = settings.rules[rule]
    if not config.enabled:
        return None
    actual = Decimal(str(actual))
    target = Decimal(str(target)) if target is not None else None
    if rule in {'price', 'returns', 'drr'} and target is None:
        return None
    for level in ('critical', 'serious'):
        threshold = getattr(config, level)
        if threshold is None:
            continue
        basis = actual
        if rule == 'profit':
            if level == 'critical':
                basis = Decimal(str(loss)) if loss is not None else actual
            elif target is None:
                continue
            else:
                threshold += target
        elif rule == 'stock' and level == 'serious':
            if target is None:
                continue
            threshold += target
        elif rule in {'returns', 'drr'}:
            threshold *= target
        elif rule == 'price':
            threshold += target
        elif rule == 'stale':
            threshold += target or 0
        if rule in LOW:
            hit = basis <= threshold if rule == 'sales_drop' or (rule == 'stock' and level == 'critical') else basis < threshold
        else:
            hit = basis >= threshold if (rule, level) in {('budget', 'serious'), ('drr', 'critical')} else basis > threshold
        if hit or (rule == 'stale' and failed and level == 'critical'):
            return AttentionSignal(level=level, rule=rule, threshold=threshold, actual=basis, text=LABELS[rule])
    return None


def metric_attention(settings, metric, value, previous=None, *, target=None):
    if value is None:
        return None
    if metric in {'profit', 'profit_known', 'profit_net', 'profit_net_known', 'margin',
                  'gross_profit', 'operating_profit', 'before_tax', 'net_profit', 'marketplace_margin'}:
        return evaluate(settings, 'profit', value, target=target)
    if metric in {'revenue', 'revenue_operational', 'units', 'sales_quantity', 'sales_amount', 'net_amount', 'net_revenue'} and previous:
        return evaluate(settings, 'sales_drop', (value - previous) * 100 / abs(previous))
    if metric == 'drr':
        return evaluate(settings, 'drr', value, target=target)
    return None


def for_cell(settings, metric, cell, previous=None):
    value = cell.get('value')
    before = previous.get('value') if previous else None
    return metric_attention(settings, metric, Decimal(value) if value is not None else None,
                            Decimal(before) if before is not None else None)


def annotate_cells(settings, current, previous=None):
    for key, cell in current.items():
        warning = for_cell(settings, key, cell, (previous or {}).get(key))
        if warning:
            cell['attention'] = warning.model_dump(mode='json')


def annotate_sales(db, user, result):
    from copy import deepcopy
    result = deepcopy(result)
    settings = read(db, user)
    for row in [result, *result['providers']]:
        annotate_cells(settings, row['current'], row.get('previous'))
    for point in result['daily']:
        annotate_cells(settings, point['metrics'], point.get('previous_metrics'))
    return result


def annotate_report(settings, result):
    for row in [result['totals'], *result['rows'], *(row for group in result.get('marginals', {}).values() for row in group)]:
        annotate_cells(settings, row['metrics'], row.get('previous'))
    return result


def annotate_pnl(db, user, result, budget=False):
    settings = read(db, user)
    months = result.get('months', [result])
    old = {}
    for month in months:
        current = {}
        for row in [*month.get('rows', []), *month.get('totals', [])]:
            key = row.get('code', row.get('key'))
            value = row.get('amount') or (row.get('draft_amount') if row.get('known_count') else None)
            value = Decimal(value) if value is not None else None
            warning = metric_attention(settings, key, value, old.get(key))
            if budget and row.get('sign') == -1 and value is not None and row.get('plan') and Decimal(row['plan']) > 0:
                warning = evaluate(settings, 'budget', value * 100 / Decimal(row['plan'])) or warning
            if warning:
                row['attention'] = warning.model_dump(mode='json')
            current[key] = value
        old = current
    return result


def policy_targets(db, user, sku_ids):
    from ..workspace_models import ProductPolicy
    if not sku_ids or (db.get_bind().dialect.name == 'sqlite' and not inspect(db.connection()).has_table(ProductPolicy.__tablename__)):
        return {}
    return {row.sku_id: row for row in db.scalars(select(ProductPolicy).where(
        ProductPolicy.tenant_id == user['tenant_id'], ProductPolicy.sku_id.in_(sku_ids)))}


def annotate_unit(db, user, rows):
    settings = read(db, user)
    policies = policy_targets(db, user, {row['sku_id'] for row in rows})
    for row in rows:
        policy = policies.get(row['sku_id'])
        warning = evaluate(settings, 'profit', row.get('margin'), target=policy.min_margin_pct if policy else None,
                           loss=row.get('profit'))
        if warning:
            row['attention'] = warning.model_dump(mode='json')


def annotate_prices(db, user, result):
    from copy import deepcopy
    if 'finance.read' not in permissions(user):
        return result
    result = deepcopy(result)
    settings = read(db, user)
    policies = policy_targets(db, user, {row['id'] for row in result['items']})
    for row in result['items']:
        policy = policies.get(row['id'])
        threshold = policy.price_floor * row['unit_factor'] if policy and row.get('unit_factor') else None
        warning = evaluate(settings, 'price', row['price'].get('value'), target=threshold)
        if warning:
            row['attention'] = warning.model_dump(mode='json')
    return result
