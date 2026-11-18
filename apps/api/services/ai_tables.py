"""Versioned tables, role ACL, server queries and atomic cell history/audit."""
from ..security import effective_roles
import base64
import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import Numeric, cast, func, select
from ..ai_table_models import AITable as Table, AITableColumn as Column, AITableRow as Row, AITableView as View, AITableCellHistory as History
from ..ai_table_schemas import Filter, Sort
from ..models import now
from ..security import permissions
from .audit import log
from .ai_table_formula import evaluate, Parser, FormulaError

CAP = 12000


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def allowed(user, write=False):
    if ('tables.write' if write else 'tables.read') not in permissions(user): raise HTTPException(403, 'Недостаточно прав на таблицы')
    # Shared spreadsheets cannot safely represent a partially visible assortment.
    from .calculation_center import whole_workspace
    whole_workspace(user)


def can_access(table, user, write=False, db=None):
    if table.tenant_id != user['tenant_id']: return False
    if write and table.source_kind == 'system': return False
    roles = effective_roles(user)
    if table.binding and table.binding.get('target') == 'source_snapshot':
        if not set(table.binding['permissions']) <= permissions(user): return False
        if table.binding.get('payroll'):
            from .cash_ledger import can_payroll
            if db is None or not can_payroll(db, user): return False
    if table.binding and table.binding.get('target') == 'product_costs':
        if not roles & {'finance', 'head', 'admin'}:
            return False
        if ('finance.write' if write else 'finance.read') not in permissions(user):
            return False
    return (table.owner == user['id'] or 'admin' in roles or
            bool(roles & set(table.acl.get('write', []))) or
            (not write and bool(roles & set(table.acl.get('read', [])))))


def table(db, user, identity, write=False, lock=False):
    allowed(user, write)
    if identity.startswith('system:'):
        from .ai_table_sources import system_table
        obj = system_table(user, identity)
    else:
        query = select(Table).where(Table.id == identity, Table.tenant_id == user['tenant_id'], Table.deleted_at.is_(None))
        obj = db.scalar(query.with_for_update() if lock else query)
    if obj is None: raise HTTPException(404, 'Таблица не найдена')
    if not can_access(obj, user, write, db): raise HTTPException(403, 'Таблица доступна только разрешённым ролям')
    return obj


def columns(db, obj):
    if obj.id.startswith('system:'):
        from .ai_table_sources import system_columns
        return system_columns(obj, db)
    return list(db.scalars(select(Column).where(Column.tenant_id == obj.tenant_id, Column.table_id == obj.id,
                      Column.deleted_at.is_(None)).order_by(Column.position, Column.id)))


def owned(db, model, obj, identity):
    conditions = [model.tenant_id == obj.tenant_id, model.table_id == obj.id, model.id == identity]
    if hasattr(model, 'deleted_at'): conditions.append(model.deleted_at.is_(None))
    result = db.scalar(select(model).where(*conditions).with_for_update())
    if result is None: raise HTTPException(404, 'Объект таблицы не найден')
    return result


def version(obj, expected, current=None):
    if obj.version != expected:
        raise HTTPException(409, {'message': 'Данные изменились', 'id': obj.id, 'version': obj.version, 'current': current})


def present(obj, fields):
    return {key: getattr(obj, key) for key in fields.split()}


def table_out(obj):
    return present(obj, 'id name description owner acl source_kind version binding')


def column_out(obj):
    return present(obj, 'id key title type config position width hidden version')


def detail(db, obj):
    views = [] if obj.id.startswith('system:') else list(db.scalars(select(View).where(View.tenant_id == obj.tenant_id, View.table_id == obj.id).order_by(View.created_at, View.id)))
    return {**table_out(obj), 'columns': [column_out(c) for c in columns(db, obj)],
            'views': [present(v, 'id name kind filters sorts group_by hidden_columns column_widths layout version') for v in views]}


def changed(db, user, obj, row_ids=(), kind='cells'):
    obj.version += 1; obj.updated_at = now()
    log(db, user, 'table_changed', {'table_id': obj.id, 'rows': list(row_ids)[:500], 'all_rows': len(row_ids) > 500,
                                   'version': obj.version, 'kind': kind})


def create(db, user, body):
    allowed(user, True)
    obj = Table(tenant_id=user['tenant_id'], owner=user['id'], **body.model_dump())
    db.add(obj); db.flush()
    log(db, user, 'table_changed', {'table_id': obj.id, 'rows': [], 'version': obj.version, 'kind': 'created'})
    return obj


def validate_config(db, user, obj, body):
    config = body.config
    if len(json.dumps(config).encode()) > 16000: raise HTTPException(422, 'Слишком большой конфиг колонки')
    if body.type in ('select', 'multiselect'):
        choices = config.get('choices')
        if not isinstance(choices, list) or not choices or len(choices) > 200 or any(not isinstance(c, str) or not c or len(c) > 200 for c in choices):
            raise HTTPException(422, 'Укажите варианты выбора')
    if body.type == 'formula':
        try: Parser(config.get('expression')).parse()
        except (FormulaError, TypeError): raise HTTPException(422, 'Некорректная формула') from None
    if body.type == 'ai':
        if not isinstance(config.get('prompt'), str) or not 1 <= len(config['prompt']) <= 4000:
            raise HTTPException(422, 'Укажите промпт ИИ-колонки')
        if config.get('result_type', 'text') not in ('text', 'number', 'select', 'json'): raise HTTPException(422, 'Неизвестный тип результата ИИ')
        if config.get('result_type') == 'select' and (not isinstance(config.get('choices'), list) or not config['choices'] or len(config['choices']) > 200 or any(not isinstance(v, str) for v in config['choices'])):
            raise HTTPException(422, 'Укажите варианты ИИ-ответа')
        if not isinstance(config.get('example', ''), str) or len(config.get('example', '')) > 2000:
            raise HTTPException(422, 'Примеры — текст до 2000 символов')
        if type(config.get('auto_accept', False)) is not bool: raise HTTPException(422, 'Автопринятие должно быть логическим значением')
    if body.type == 'link':
        if config.get('target') not in ('product', 'sku', 'supplier', 'employee', 'row'): raise HTTPException(422, 'Укажите вид связанного объекта')
        if config['target'] == 'row': table(db, user, str(config.get('table_id', '')))
    if body.type == 'lookup':
        link = next((c for c in columns(db, obj) if c.key == config.get('link_column') and c.type == 'link'), None)
        if link is None or not isinstance(config.get('field'), str): raise HTTPException(422, 'Lookup требует колонку связи и поле')
        from .ai_table_sources import check_lookup_field
        check_lookup_field(user, link, config['field'])


def normalize(column, value):
    if value is None or value == '': return None
    kind, config = column.type, column.config
    if kind == 'ai': kind = config.get('result_type', 'text')
    try:
        if kind in ('number', 'percent', 'money'):
            if isinstance(value, bool) or (kind == 'money' and isinstance(value, float)): raise ValueError('Передайте деньги целыми копейками')
            number = Decimal(str(value))
            if not number.is_finite() or abs(number) > Decimal('999999999999999'): raise ValueError('Число вне диапазона')
            if kind == 'money':
                if number != number.to_integral_value(): raise ValueError('Деньги передаются целым числом копеек')
                return int(number)
            if max(0, -number.as_tuple().exponent) > 6: raise ValueError('Не более шести знаков после запятой')
            return format(number, 'f')
        if kind == 'checkbox':
            if type(value) is not bool: raise ValueError('Ожидается логическое значение')
        elif kind == 'date': return date.fromisoformat(value).isoformat()
        elif kind in ('select', 'multiselect'):
            choices = value if kind == 'multiselect' else [value]
            if not isinstance(choices, list) or len(choices) > 200 or any(v not in config.get('choices', []) for v in choices): raise ValueError('Значение вне списка')
            if kind == 'multiselect': return list(dict.fromkeys(choices))
        elif kind == 'link':
            values = value if config.get('multiple') else [value]
            if not isinstance(values, list) or len(values) > 100 or any(not isinstance(v, str) or not 1 <= len(v) <= 64 for v in values): raise ValueError('Ожидаются идентификаторы объектов')
        elif kind == 'text':
            if not isinstance(value, str) or len(value) > 10000: raise ValueError('Ожидается текст до 10000 символов')
        elif kind == 'json':
            if len(json.dumps(value, allow_nan=False)) > 16000: raise ValueError('Слишком большой JSON')
        elif kind not in ('formula', 'lookup'): raise ValueError('Неизвестный тип')
    except (ValueError, TypeError, InvalidOperation): raise HTTPException(422, f'Некорректное значение колонки «{column.title}»') from None
    return value


def computed(db, user, obj, cols, cells, stack=None):
    from .ai_table_sources import lookup
    result, missing, visiting = dict(cells), {}, set(stack or ())
    by_key = {c.key: c for c in cols}
    done = set(); restricted = restricted_columns(db, user, cols)
    def resolve(key):
        col = by_key.get(key)
        if col is None: raise ValueError('Нет колонки')
        if key in restricted:
            result[key] = None; missing[key] = 'нет данных: нет права на исходное поле'
            return None
        if col.type not in ('formula', 'lookup') or key in done: return result.get(key)
        token = (obj.id, key)
        if token in visiting: return '#ОШИБКА: циклическая ссылка'
        visiting.add(token)
        if col.type == 'formula': value = evaluate(col.config.get('expression'), resolve)
        else:
            linked = by_key.get(col.config.get('link_column'))
            try: value = lookup(db, user, linked, col.config.get('field'), result.get(linked.key) if linked else None, visiting)
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 422): raise
                value = '#ОШИБКА: проверьте связанную колонку' if exc.status_code == 422 else None
        visiting.remove(token); done.add(key); result[key] = value
        if value is None: missing[key] = 'нет данных: связанный объект или поле недоступны'
        return value
    for col in cols:
        resolve(col.key)
        if result.get(col.key) is None: missing.setdefault(col.key, 'нет данных: значение не заполнено')
    return result, missing


def restricted_columns(db, user, cols, seen=None):
    from .ai_table_sources import check_lookup_field
    by_key = {c.key:c for c in cols}; restricted = set(); seen = set(seen or ())
    for col in cols:
        if (col.config.get('permission') == 'finance.read' or col.config.get('data_class') == 'finance') and 'finance.read' not in permissions(user):
            restricted.add(col.key)
        if col.type == 'lookup':
            try: check_lookup_field(user, by_key.get(col.config.get('link_column')), col.config.get('field'))
            except HTTPException: restricted.add(col.key)
            linked = by_key.get(col.config.get('link_column'))
            if linked and linked.config.get('target') == 'row':
                try:
                    target = table(db, user, linked.config['table_id']); field = col.config.get('field')
                    marker = (target.id, field)
                    if marker in seen or len(seen) >= 15:
                        restricted.add(col.key)
                    else:
                        target_cols = columns(db, target)
                        if field not in {c.key for c in target_cols} or field in restricted_columns(db, user, target_cols, seen | {marker}):
                            restricted.add(col.key)
                except HTTPException: restricted.add(col.key)
        if col.type == 'link' and col.config.get('target') == 'row':
            try: table(db, user, col.config.get('table_id', ''))
            except HTTPException: restricted.add(col.key)
        if col.type == 'link' and col.config.get('target') in ('supplier', 'employee'):
            right = 'suppliers.read' if col.config['target'] == 'supplier' else 'team.read'
            if right not in permissions(user): restricted.add(col.key)
    for _ in cols:
        previous = set(restricted)
        for col in cols:
            dependencies = set(re.findall(r'\{([a-zA-Z][a-zA-Z0-9_]*)\}',
                                   col.config.get('expression', '') if col.type == 'formula' else col.config.get('prompt', '') if col.type == 'ai' else ''))
            if col.type == 'lookup': dependencies.add(col.config.get('link_column'))
            if dependencies & restricted: restricted.add(col.key)
        if previous == restricted: break
    return restricted


def row_out(db, user, obj, cols, row):
    cells, missing = computed(db, user, obj, cols, row.cells)
    return {'id': row.id, 'cells': {c.key: cells.get(c.key) for c in cols}, 'missing': missing,
            'version': row.version, 'position': row.position}


def history(db, user, obj, row, before, after):
    for key in set(before) | set(after):
        if before.get(key) != after.get(key):
            db.add(History(tenant_id=obj.tenant_id, table_id=obj.id, row_id=row.id, column_key=key, actor=user['id'],
                           before={'value': before.get(key)}, after={'value': after.get(key)}, row_version=row.version))


def validate_cells(db, user, obj, cols, cells):
    by_key = {c.key: c for c in cols}; result = {}
    restricted = restricted_columns(db, user, cols)
    for key, value in cells.items():
        col = by_key.get(key)
        if col is None: raise HTTPException(422, 'Неизвестная колонка: ' + key)
        if key in restricted: raise HTTPException(403, 'Нет доступа к исходным полям колонки')
        if col.type in ('formula', 'lookup'): raise HTTPException(422, 'Вычисляемую колонку нельзя править вручную')
        result[key] = normalize(col, value)
        if col.type == 'link' and result[key] is not None:
            from .ai_table_sources import linked_object
            for identity in result[key] if col.config.get('multiple') else [result[key]]: linked_object(db, user, col, identity)
    return result


def add_rows(db, user, obj, inputs):
    cols = columns(db, obj)
    count = db.scalar(select(func.count()).select_from(Row).where(Row.table_id == obj.id, Row.deleted_at.is_(None)))
    if count + len(inputs) > CAP: raise HTTPException(422, 'Предел таблицы — 12000 строк')
    position = db.scalar(select(func.max(Row.position)).where(Row.table_id == obj.id)) or 0
    rows = []
    for index, source in enumerate(inputs, 1):
        values = validate_cells(db, user, obj, cols, source.cells)
        values, _ = computed(db, user, obj, cols, values)
        row = Row(id=str(uuid4()), tenant_id=obj.tenant_id, table_id=obj.id, cells=values, position=position + index,
                  created_by=user['id'], updated_by=user['id'], version=1)
        db.add(row); rows.append(row)
    db.flush()
    for row in rows: history(db, user, obj, row, {}, row.cells)
    changed(db, user, obj, [r.id for r in rows], 'rows_created')
    return rows


def patch_cells(db, user, obj, edits):
    cols = columns(db, obj); grouped = defaultdict(list)
    for edit in edits: grouped[edit.row_id].append(edit)
    rows = []
    for identity, part in sorted(grouped.items()):
        row = owned(db, Row, obj, identity)
        if len({e.key for e in part}) != len(part): raise HTTPException(422, 'Повтор ячейки в пакете')
        values = validate_cells(db, user, obj, cols, {e.key: e.value for e in part})
        for edit in part: version(row, edit.version, {'key': edit.key, 'value': row.cells.get(edit.key)})
        before = row.cells; row.cells, _ = computed(db, user, obj, cols, {**before, **values})
        row.version += 1; row.updated_by = user['id']; row.updated_at = now()
        history(db, user, obj, row, before, row.cells); rows.append(row)
    changed(db, user, obj, list(grouped))
    return rows


def query_parts(db, obj, filters, sorts):
    cols = {c.key: c for c in columns(db, obj)}
    conditions, order = [], []
    def expression(key):
        col = cols.get(key)
        if col is None: raise HTTPException(422, 'Неизвестная колонка фильтра или сортировки')
        value = Row.cells[key].as_string()
        if col.type == 'checkbox': return Row.cells[key].as_boolean()
        return cast(value, Numeric(30, 6)) if col.type in ('number', 'percent', 'money') else value
    def filter_value(col, value):
        value = normalize(col, value)
        return Decimal(str(value)) if value is not None and col.type in ('number', 'percent', 'money') else value
    for item in filters:
        expr = expression(item.key); value = item.value
        if item.op in ('empty', 'not_empty'):
            conditions.append(expr.is_(None) if item.op == 'empty' else expr.is_not(None)); continue
        if item.op == 'in':
            if not isinstance(value, list) or len(value) > 100: raise HTTPException(422, 'Список фильтра до 100 значений')
            values = [filter_value(cols[item.key], v) for v in value]
            conditions.append(expr.in_(values)); continue
        value = filter_value(cols[item.key], value)
        if item.op == 'contains':
            if cols[item.key].type != 'text' or not isinstance(value, str): raise HTTPException(422, 'Поиск подстроки доступен для текста')
            conditions.append(expr.icontains(value, autoescape=True))
        elif item.op in ('gt', 'gte', 'lt', 'lte') and value is None: raise HTTPException(422, 'Нужна граница фильтра')
        elif item.op == 'eq': conditions.append(expr == value)
        elif item.op == 'ne': conditions.append(expr != value)
        elif item.op == 'gt': conditions.append(expr > value)
        elif item.op == 'gte': conditions.append(expr >= value)
        elif item.op == 'lt': conditions.append(expr < value)
        elif item.op == 'lte': conditions.append(expr <= value)
    for item in sorts:
        expr = expression(item.key)
        order.append((expr.desc() if item.direction == 'desc' else expr.asc()).nulls_last())
    return conditions, [*order, Row.position, Row.id]


def encode_cursor(payload):
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode()


def offset_cursor(cursor, fingerprint):
    if cursor is None: return 0
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor))
        if data['q'] != fingerprint: raise HTTPException(409, 'Таблица или запрос изменились; начните чтение заново')
        offset = data['offset']
        if type(offset) is not int or not 0 <= offset <= 10000000: raise ValueError()
        return offset
    except (ValueError, KeyError, TypeError): raise HTTPException(422, 'Некорректный курсор') from None


def get_rows(db, user, obj, filters, sorts, limit, cursor=None, since=None, until=None):
    if obj.source_kind == 'system':
        from .ai_table_sources import get_rows as system_rows
        return system_rows(db, user, obj, filters, sorts, limit, cursor, since, until)
    if since or until: raise HTTPException(422, 'Период задаётся для системного источника; в своей таблице используйте фильтр даты')
    cols = columns(db, obj); by_key = {c.key:c for c in cols}
    dynamic_query = any(by_key.get(v.key) is not None and by_key[v.key].type in ('formula', 'lookup', 'ai') for v in [*filters, *sorts])
    if dynamic_query:
        # Derived values are resolved with the current reader's rights; a linked
        # product or table can change without a local row mutation.
        from .ai_table_sources import filtered
        rows = list(db.scalars(select(Row).where(Row.tenant_id == obj.tenant_id, Row.table_id == obj.id, Row.deleted_at.is_(None)).order_by(Row.position, Row.id)))
        rendered = {r.id:row_out(db, user, obj, cols, r) for r in rows}
        values = [{'__row_id':r['id'], '__position':r['position'], **r['cells']} for r in rendered.values()]
        values = filtered(values, filters, sorts, cols)
        fingerprint = digest([obj.id, obj.version, values, [f.model_dump() for f in filters], [s.model_dump() for s in sorts]])
        offset = offset_cursor(cursor, fingerprint)
        return {'items':[rendered[r['__row_id']] for r in values[offset:offset + limit]], 'version':obj.version,
                'next_cursor':encode_cursor({'q':fingerprint,'offset':offset + limit}) if len(values) > offset + limit else None,
                'reason':'нет данных: строки не прошли фильтр' if not values else None}
    fingerprint = digest([obj.id, obj.version, [f.model_dump() for f in filters], [s.model_dump() for s in sorts]])
    offset = offset_cursor(cursor, fingerprint)
    conditions, order = query_parts(db, obj, filters, sorts)
    rows = list(db.scalars(select(Row).where(Row.tenant_id == obj.tenant_id, Row.table_id == obj.id,
                Row.deleted_at.is_(None), *conditions).order_by(*order).offset(offset).limit(limit + 1)))
    more = len(rows) > limit
    return {'items': [row_out(db, user, obj, cols, r) for r in rows[:limit]], 'version': obj.version,
            'next_cursor': encode_cursor({'q': fingerprint, 'offset': offset + limit}) if more else None,
            'reason': 'нет данных: таблица пуста или строки не прошли фильтр' if not rows else None}


def validate_view(db, obj, body):
    cols = {c.key for c in columns(db, obj)}
    requested = (set(body.hidden_columns) | set(body.column_widths) | set(body.layout.column_order) |
                 set(body.layout.wrap_columns) | ({body.group_by} if body.group_by else set()) |
                 ({body.layout.photo_column} if body.layout.photo_column else set()))
    if len(set(body.layout.column_order)) != len(body.layout.column_order):
        raise HTTPException(422, 'Порядок колонок содержит повторы')
    if requested - cols or any(type(w) is not int or not 40 <= w <= 2000 for w in body.column_widths.values()):
        raise HTTPException(422, 'Некорректные колонки или ширина вида')
    query_parts(db, obj, body.filters, body.sorts)


def recalculate(db, user, obj):
    cols = columns(db, obj)
    for row in db.scalars(select(Row).where(Row.table_id == obj.id, Row.tenant_id == obj.tenant_id, Row.deleted_at.is_(None))):
        before = row.cells; values, _ = computed(db, user, obj, cols, before)
        if values != before:
            row.cells = values; row.version += 1; row.updated_by = user['id']; row.updated_at = now()
            history(db, user, obj, row, before, values)
