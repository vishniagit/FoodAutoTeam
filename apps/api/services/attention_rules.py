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

Rule = Literal['profit', 'sales_drop', 'stock', 'returns', 'drr', 'budget', 'expense_review', 'price', 'stale', 'forecast_gap',
               'task_deadline', 'content_missing', 'processing_error', 'feedback_unanswered', 'cohort_gap', 'ad_cluster_waste', 'lost_revenue']
Level = Literal['critical', 'serious']
Provider = Literal['wb', 'ozon', 'ym']
SourceKind = Literal['sales', 'prices', 'finance', 'tonya', 'unit_sheet', 'fulfillment', 'stock', 'ads',
                     'synchronizations', 'feedback', 'content']
FRESHNESS_DAYS: dict[SourceKind, int] = {
    'sales': 2, 'prices': 2, 'finance': 8, 'tonya': 2, 'unit_sheet': 2, 'fulfillment': 2,
    'stock': 2, 'ads': 2,
    'synchronizations': 2, 'feedback': 2, 'content': 2,
}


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


class Targets(BaseModel):
    model_config = ConfigDict(extra='forbid')
    drr: Decimal | None = Field(Decimal('10'), ge=0, le=100)
    drr_providers: dict[Provider, Decimal] = Field(default_factory=dict)
    drr_categories: dict[str, Decimal] = Field(default_factory=dict)
    margin: Decimal | None = Field(None, ge=0, le=100)
    margin_categories: dict[str, Decimal] = Field(default_factory=dict)

    @model_validator(mode='after')
    def valid_overrides(self):
        for overrides in (self.drr_providers, self.drr_categories, self.margin_categories):
            if any(not key.strip() or len(key) > 256 or not Decimal(0) <= value <= Decimal(100)
                   for key, value in overrides.items()):
                raise ValueError('Цель должна быть от 0 до 100 %, название категории — до 256 символов')
        return self


class Thresholds(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0)
    rules: dict[Rule, Threshold]
    targets: Targets = Field(default_factory=Targets)
    freshness_days: dict[SourceKind, int] = Field(default_factory=lambda: FRESHNESS_DAYS.copy())

    @model_validator(mode='after')
    def valid_rules(self):
        if any(not 1 <= days <= 365 for days in self.freshness_days.values()):
            raise ValueError('Норма свежести должна быть от 1 до 365 дней')
        for rule, value in self.rules.items():
            if rule == 'ad_cluster_waste' and any(level is not None and level < 0 for level in (value.serious, value.critical)):
                raise ValueError('Порог расхода кластера должен быть неотрицательным')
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
    'forecast_gap': Threshold(critical=0),
    'task_deadline': Threshold(serious=-1, critical=0),
    'content_missing': Threshold(serious=0),
    'processing_error': Threshold(critical=0),
    'feedback_unanswered': Threshold(serious=2, critical=7),
    'cohort_gap': Threshold(serious=0),
    'lost_revenue': Threshold(serious='5000.00', critical='20000.00'),
    'ad_cluster_waste': Threshold(serious=Decimal('300.00')),
}
LABELS = {
    'profit': 'Убыток или маржа ниже цели', 'sales_drop': 'Падение продаж, %',
    'stock': 'Недостаточный остаток', 'returns': 'Доля возвратов выше среднего',
    'drr': 'ДРР выше цели', 'budget': 'Исполнение бюджета, %',
    'expense_review': 'Расход без статьи или на проверке, дней',
    'price': 'Цена ниже минимума', 'stale': 'Источник устарел или синхронизация упала',
    'forecast_gap': 'Прогноз показывает кассовый разрыв',
    'task_deadline': 'До срока задачи остался рабочий день или срок истёк',
    'content_missing': 'В карточке не хватает материалов',
    'processing_error': 'Ошибка обработки',
    'feedback_unanswered': 'Обращение без ответа дольше нормы',
    'cohort_gap': 'Нет выкупов за совпадающий период воронки',
    'lost_revenue': 'Упущенная выручка за окно, ₽',
    'ad_cluster_waste': 'Тратит без заказов',
}
LOW = {'profit', 'sales_drop', 'stock', 'price'}


def read(db, user):
    # Lightweight SQLite fixtures may intentionally create only source tables.
    exists = db.get_bind().dialect.name != 'sqlite' or inspect(db.connection()).has_table(AttentionSettings.__tablename__)
    row = db.get(AttentionSettings, user['tenant_id']) if exists else None
    stored = row.rules if row else {}
    return Thresholds(version=row.version if row else 0, rules={**DEFAULTS, **stored.get('rules', stored)},
                      targets=stored.get('targets', {}),
                      freshness_days={**FRESHNESS_DAYS, **stored.get('freshness_days', {})})


def can_write(user):
    return 'attention.write' in permissions(user) and bool(effective_roles(user) & {'admin', 'head'})


def save(db, user, body):
    if not can_write(user):
        raise HTTPException(403, 'Пороги меняют руководитель и администратор')
    before = read(db, user)
    if body.version != before.version:
        raise HTTPException(409, 'Пороги изменились. Обновите страницу')
    updated = Thresholds(version=before.version + 1, rules={**before.rules, **body.rules},
                         targets=body.targets if 'targets' in body.model_fields_set else before.targets,
                         freshness_days={**before.freshness_days,
                                         **(body.freshness_days if 'freshness_days' in body.model_fields_set else {})})
    rules = updated.model_dump(mode='json', exclude={'version'})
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
    if rule == 'drr' and target == 0 and actual <= 0:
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
            hit = basis >= threshold if (rule, level) in {('budget', 'serious'), ('drr', 'critical'), ('lost_revenue', 'serious'), ('lost_revenue', 'critical'), ('ad_cluster_waste', 'serious'), ('ad_cluster_waste', 'critical')} else basis > threshold
        if hit or (rule == 'stale' and failed and level == 'critical'):
            return AttentionSignal(level=level, rule=rule, threshold=threshold, actual=basis, text=LABELS[rule])
    return None


def drr_target(settings, provider=None, category=None):
    return settings.targets.drr_categories.get(category, settings.targets.drr_providers.get(provider, settings.targets.drr))


def margin_target(settings, category=None, policy=None):
    if policy is not None and policy.min_margin_pct is not None:
        return policy.min_margin_pct
    return settings.targets.margin_categories.get(category, settings.targets.margin)


def scope(filters, key):
    values = filters.get(key) or []
    return values[0] if len(values) == 1 else None


def metric_attention(settings, metric, value, previous=None, *, provider=None, category=None, policy=None):
    if value is None:
        return None
    if metric == 'margin':
        return evaluate(settings, 'profit', value, target=margin_target(settings, category, policy))
    if metric in {'profit', 'profit_known', 'profit_net', 'profit_net_known',
                  'gross_profit', 'operating_profit', 'before_tax', 'net_profit', 'marketplace_margin'}:
        return evaluate(settings, 'profit', value)
    if metric in {'revenue', 'revenue_operational', 'units', 'sales_quantity', 'sales_amount', 'net_amount', 'net_revenue'} and previous:
        return evaluate(settings, 'sales_drop', (value - previous) * 100 / abs(previous))
    if metric == 'drr':
        return evaluate(settings, 'drr', value, target=drr_target(settings, provider, category))
    return None


def for_cell(settings, metric, cell, previous=None, **context):
    value = cell.get('value')
    before = previous.get('value') if previous else None
    return metric_attention(settings, metric, Decimal(value) if value is not None else None,
                            Decimal(before) if before is not None else None, **context)


def annotate_cells(settings, current, previous=None, **context):
    for key, cell in current.items():
        warning = for_cell(settings, key, cell, (previous or {}).get(key), **context)
        if warning:
            cell['attention'] = warning.model_dump(mode='json')


def annotate_sales(db, user, result, provider=None):
    from copy import deepcopy
    result = deepcopy(result)
    settings = read(db, user)
    provisional = {point['provider'] for point in result['daily'] if point.get('provisional')}
    for row in [result, *result['providers']]:
        channel = row.get('provider', provider)
        incomplete = channel in provisional if channel in ('wb', 'ozon', 'ym') else bool(provisional)
        annotate_cells(settings, row['current'], None if incomplete else row.get('previous'), provider=channel)
    for point in result['daily']:
        annotate_cells(settings, point['metrics'], None if point.get('provisional') else point.get('previous_metrics'),
                       provider=point.get('provider', provider))
    return result


def annotate_report(db, user, settings, result, filters):
    rows = [result['totals'], *result['rows'], *(row for group in result.get('marginals', {}).values() for row in group)]
    if result['source'] != 'system':
        for row in rows:
            annotate_cells(settings, row['metrics'], row.get('previous'))
        return result
    default_sku = scope(filters, 'sku')
    sku_ids = {row.get('dimensions', {}).get('sku', default_sku) for row in rows
               if {'margin', 'drr'} & row['metrics'].keys()} - {None}
    policies = policy_targets(db, user, sku_ids) if 'margin' in result['totals']['metrics'] else {}
    categories = sku_categories(db, user, sku_ids)
    for row in rows:
        dims = row.get('dimensions', {})
        sku_id = dims.get('sku', default_sku)
        annotate_cells(settings, row['metrics'], row.get('previous'),
                       provider=dims.get('provider', scope(filters, 'provider')),
                       category=dims.get('category', scope(filters, 'category') or categories.get(sku_id)),
                       policy=policies.get(sku_id))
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


def sku_categories(db, user, sku_ids):
    from ..models import SKU
    if not sku_ids:
        return {}
    return dict(db.execute(select(SKU.id, SKU.category).where(
        SKU.tenant_id == user['tenant_id'], SKU.id.in_(sku_ids))).all())


def unit_signal(settings, row, categories, policies):
    sku_id = row['sku_id']
    return evaluate(settings, 'profit', row.get('margin'),
                    target=margin_target(settings, categories.get(sku_id), policies.get(sku_id)),
                    loss=row.get('profit'))


def annotate_unit(db, user, rows):
    settings = read(db, user)
    sku_ids = {row['sku_id'] for row in rows}
    policies = policy_targets(db, user, sku_ids)
    categories = sku_categories(db, user, sku_ids)
    for row in rows:
        warning = unit_signal(settings, row, categories, policies)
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
