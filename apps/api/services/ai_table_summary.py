"""Reader-safe aggregates over the complete filtered table, never a cursor page."""
import json
from decimal import Decimal, InvalidOperation, localcontext
from fastapi import HTTPException
from sqlalchemy import select, func, cast, Numeric
from ..ai_table_models import AITableRow as Row
from . import ai_tables as tables



def numeric_values(items, key):
    values = []
    for row in items:
        raw = row['cells'].get(key)
        if raw is None or isinstance(raw, (bool, dict, list)):
            continue
        try:
            value = Decimal(str(raw))
        except (InvalidOperation, ValueError):
            continue
        if value.is_finite():
            values.append(value)
    return values


def aggregate(items, keys):
    values = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for key in keys:
            numbers = numeric_values(items, key)
            count = len(numbers)
            total = sum(numbers, Decimal(0))
            values[key] = {'count': count, 'sum': format(total.normalize(), 'f') if count else None,
                           'avg': format((total / count).normalize(), 'f') if count else None}
    return values

def summary(db, user, obj, filters, group_by=None, since=None, until=None):
    cols = tables.columns(db, obj)
    by_key = {c.key: c for c in cols}
    if group_by and group_by not in by_key:
        raise HTTPException(422, 'Неизвестная колонка группировки')
    restricted = tables.restricted_columns(db, user, cols)
    if any(f.key in restricted for f in filters):
        raise HTTPException(403, 'Недостаточно прав на колонку')
    simple = not restricted and obj.source_kind != 'system' and all(c.type not in ('formula', 'lookup', 'ai') for c in cols)
    if simple and (not group_by or by_key[group_by].type in ('text', 'number', 'money', 'percent', 'date', 'select', 'checkbox')):
        if since or until:
            raise HTTPException(422, 'Период своей таблицы задаётся фильтром даты')
        conditions, _ = tables.query_parts(db, obj, filters, [])
        numeric = [c.key for c in cols if c.type in ('number', 'money', 'percent')]
        expressions = [func.count()]
        for key in numeric:
            value = cast(Row.cells[key].as_string(), Numeric(30, 6))
            expressions.extend((func.count(value), func.sum(value)))
        base = [Row.tenant_id == obj.tenant_id, Row.table_id == obj.id, Row.deleted_at.is_(None), *conditions]

        def pack(record):
            columns = {}
            with localcontext() as ctx:
                ctx.prec = 50
                for index, key in enumerate(numeric):
                    count, total = record[1 + index * 2:3 + index * 2]
                    columns[key] = {'count': count, 'sum': format(total.normalize(), 'f') if count else None,
                                    'avg': format((total / count).normalize(), 'f') if count else None}
            return {'count': record[0], 'columns': columns}

        result = pack(db.execute(select(*expressions).select_from(Row).where(*base)).one())
        groups = []
        if group_by:
            value = Row.cells[group_by]
            expr = value.as_integer() if by_key[group_by].type == 'money' else value.as_boolean() if by_key[group_by].type == 'checkbox' else value.as_string()
            records = db.execute(select(expr, *expressions).select_from(Row).where(*base).group_by(expr).order_by(expr))
            groups = [{'key': json.dumps(record[0], ensure_ascii=False, sort_keys=True, separators=(',', ':')),
                       'value': record[0], **pack(record[1:])} for record in records]
        return {**result, 'groups': groups, 'version': obj.version,
                'reason': 'нет данных: таблица пуста или строки не прошли фильтр' if not result['count'] else None}
    # Reuse cursor query semantics and row_out's current access checks, including
    # payroll grants, lookup/formula dependencies, deleted rows and system cache.
    # This internal read is deliberately not bounded by the public page size.
    result = tables.get_rows(db, user, obj, filters, [], 10_000_001, since=since, until=until)
    rows = result['items']
    numeric = [c.key for c in cols if c.type in ('number', 'money', 'percent', 'formula', 'lookup') or
               (c.type == 'ai' and tables.ai_result_type(c.config) == 'number')]


    groups = {}
    if group_by:
        for row in rows:
            value = row['cells'].get(group_by)
            key = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            group = groups.setdefault(key, {'key': key, 'value': value, 'rows': []})
            group['rows'].append(row)
    from .dd2_attention import strongest
    return {'count': len(rows), 'columns': aggregate(rows, numeric),
            'attention': strongest(r.get('attention') for r in rows), 'version': result['version'], 'reason': result.get('reason'),
            'groups': [{'key': g['key'], 'value': g['value'], 'count': len(g['rows']), 'columns': aggregate(g['rows'], numeric),
                        'attention': strongest(r.get('attention') for r in g['rows'])}
                       for g in groups.values()]}
