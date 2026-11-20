"""Explain table aggregates over reader-visible cells and view filters."""
import json
from collections import defaultdict
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from ...ai_table_models import AITableSourceView, AITableView
from ...ai_table_schemas import Filter
from ...security import permissions
from .. import ai_tables, dd2_attention
from ..ai_table_summary import aggregate
from .common import bad, gap, link, response, take_path, term
from .contracts import ExplainBreakdown, ExplainContributor, ExplainRow, ExplainRows, LinkNote
from .operational import Filters, parse


class TableFilters(Filters):
    table_id: str = Field(min_length=1, max_length=100)
    view_id: str | None = Field(None, max_length=64)
    group_by: list[str] = Field(default_factory=list, max_length=2)
    filters: list[Filter] = Field(default_factory=list, max_length=20)
    column: str | None = Field(None, max_length=64)
    operation: Literal['sum', 'count', 'avg'] = 'count'
    period_filtered: bool = False


def group_key(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def view_of(db, user, obj, identity):
    if obj.source_kind != 'system':
        return ai_tables.owned(db, AITableView, obj, identity)
    view = db.scalar(select(AITableSourceView).where(AITableSourceView.tenant_id == obj.tenant_id,
        AITableSourceView.source == obj.id, AITableSourceView.owner == user['id'], AITableSourceView.id == identity))
    if view is None:
        raise HTTPException(404, 'Вид не найден')
    return view


def explain(db, user, body, settings):
    options = parse(body, TableFilters)
    if body.metric != 'aggregate':
        bad()
    obj = ai_tables.table(db, user, options.table_id)
    columns = {c.key: c for c in ai_tables.columns(db, obj)}
    restricted = ai_tables.restricted_columns(db, user, list(columns.values()))
    restricted.update(key for key, c in columns.items() if c.hidden)
    if obj.id == 'system:products' and 'finance.read' not in permissions(user):
        restricted.add('cost')
    filters = options.filters
    groups = options.group_by
    if options.view_id:
        view = view_of(db, user, obj, options.view_id)
        restricted.update(view.hidden_columns or [])
        if 'filters' not in options.model_fields_set:
            filters = [Filter.model_validate(f) for f in view.filters]
        if 'group_by' not in options.model_fields_set:
            groups = [view.group_by] if view.group_by else []
    if len(set(groups)) != len(groups):
        bad('Колонки группировки должны различаться')
    requested = {*groups, *(f.key for f in filters)}
    if options.column:
        requested.add(options.column)
    if requested & restricted:
        raise HTTPException(403, 'Колонка недоступна в этом представлении')
    if requested - columns.keys():
        bad('Неизвестная колонка')
    column = columns.get(options.column)
    if not column and options.operation != 'count':
        bad('Укажите числовую колонку')
    unit = 'шт.' if options.operation == 'count' else '₽' if column.type == 'money' else '%' if column.type == 'percent' else ''
    path = take_path(body.path, groups)
    period = {'since': body.period.since, 'until': body.period.until} if obj.source_kind == 'system' and options.period_filtered else {}
    page = ai_tables.get_rows(db, user, obj, filters, [], 10_000_001, **period)
    rows = page['items']
    breadcrumbs = []
    for key, match in zip(groups, path):
        rows = [r for r in rows if group_key(r['cells'].get(key)) == match]
        if not rows:
            raise HTTPException(404, 'Группа не найдена')
        breadcrumbs.append(str(rows[0]['cells'].get(key)) if match != 'null' else 'Без значения')
    href = link('/tables/' + obj.id, view=options.view_id)
    label = {'sum': 'Сумма', 'avg': 'Среднее', 'count': 'Количество'}[options.operation]
    if column:
        label += ' · ' + column.title
    scale = Decimal(100 if column and column.type == 'money' else 1)

    def totals(items):
        if not column:
            return {'count': len(items)}
        return aggregate(items, [column.key])[column.key]

    def calculated(totals):
        raw = totals[options.operation]
        return Decimal(raw) / scale if raw is not None and options.operation != 'count' else raw

    metric = totals(rows)
    value = calculated(metric)
    formula = [term('Количество заполненных значений' if column else 'Количество строк', metric['count'], unit='шт.')]
    if options.operation != 'count':
        total = Decimal(metric['sum']) / scale if metric['sum'] is not None else None
        formula = [term('Сумма по строкам', total, unit=unit)] + ([
            term('Количество заполненных значений', metric['count'], '÷', 'шт.')] if options.operation == 'avg' else [])
    attention = dd2_attention.strongest(r.get('attention') for r in rows)
    breakdown = leaves = None
    if rows and len(path) < len(groups):
        key = groups[len(path)]
        buckets = defaultdict(list)
        for row in rows:
            buckets[group_key(row['cells'].get(key))].append(row)
        breakdown = ExplainBreakdown(dimension=key, label=columns[key].title, reconciled=options.operation != 'avg',
            items=[ExplainContributor(key=k, label=str(items[0]['cells'].get(key)) if k != 'null' else 'Без значения',
                                      value=calculated(totals(items)), attention=dd2_attention.strongest(r.get('attention') for r in items))
                   for k, items in buckets.items()])
    else:
        readable = [c.key for c in columns.values() if c.key not in restricted and c.key in ('name', 'title', 'code')]
        leaves = ExplainRows(total=len(rows), href=href, items=[
            ExplainRow(key=r['id'], label=next((str(r['cells'][k]) for k in readable if r['cells'].get(k)), f'Строка {r["position"] + 1}'),
                       value=calculated(totals([r])), source=obj.name, href=link('/tables/' + obj.id, row=r['id'])) for r in rows[:50]])
    missing = len(rows) - metric['count']
    gaps = [gap(f'У {missing} позиций сумма не определена', href)] if missing and options.operation != 'count' else []
    if not rows:
        gaps.append(gap(page['reason'] or 'Нет данных по выбранным фильтрам', href))
    return response(body, label, unit, value, breadcrumbs=breadcrumbs, formula=formula, breakdown=breakdown, rows=leaves,
                    freshness=[LinkNote(text=obj.name, href=href)], gaps=gaps, attention=[attention] if attention else [])
