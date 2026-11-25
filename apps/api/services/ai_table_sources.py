"""Read-only core adapters. Cache keys include identity, rights and payroll grant."""
import time
from collections import OrderedDict
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import func, select
from ..ai_table_models import AITable, AITableColumn
from ..models import SKU
from ..security import ROLES, permissions
from .marketplace_reports import today

SOURCES = {
    'products': ('Товары', 'catalog.read', [('code', 'Код SKU', 'text'), ('name', 'Название', 'text'), ('status', 'Статус', 'text'), ('cost', 'Себестоимость', 'money')]),
    'sales': ('Продажи SKU × день × площадка', 'sales.read', [('day', 'Дата', 'date'), ('provider', 'Площадка', 'text'), ('code', 'Код SKU', 'text'), ('name', 'Название', 'text'), ('revenue', 'Выручка', 'money'), ('units', 'Продажи, шт.', 'number'), ('returns', 'Возвраты, шт.', 'number')]),
    'stocks': ('Остатки', 'sales.read', [('code', 'Код SKU', 'text'), ('name', 'Название', 'text'), ('provider', 'Площадка', 'text'), ('available', 'Остаток', 'number')]),
    'finance': ('Финансы площадок', 'finance.read', [('provider', 'Площадка', 'text'), ('revenue', 'Выручка', 'money'), ('payout', 'К выплате', 'money'), ('fees', 'Удержания', 'money')]),
    'expenses': ('Расходы', 'finance.read', [('day', 'Дата', 'date'), ('category', 'Категория', 'text'), ('amount', 'Сумма', 'money'), ('note', 'Комментарий', 'text')]),
    'reviews': ('Отзывы', 'reviews.read', [('day', 'Дата', 'date'), ('code', 'Код SKU', 'text'), ('text', 'Текст', 'text'), ('rating', 'Оценка', 'number'), ('status', 'Статус', 'text')]),
}
CACHE = OrderedDict()
TTL = 300


def require_source(user, key):
    if key not in SOURCES: raise HTTPException(404, 'Системный источник не найден')
    if SOURCES[key][1] not in permissions(user): raise HTTPException(403, 'Недостаточно прав на системный источник')


def system_table(user, identity):
    key = identity.removeprefix('system:'); require_source(user, key)
    return AITable(id=identity, tenant_id=user['tenant_id'], name=SOURCES[key][0], description='Источник ядра, только чтение; кэш 5 минут',
                   owner='system', acl={'read': list(ROLES), 'write': []}, source_kind='system', version=1, binding=None)


CUSTOM_ENTITIES = {'products': 'product', 'expenses': 'expense'}
CUSTOM_TYPES = {'number': 'number', 'date': 'date'}


def system_columns(obj, db=None):
    """Source columns; products and expenses also carry the company's own fields."""
    key = obj.id.removeprefix('system:')
    spec = list(SOURCES[key][2])
    if db is not None and key in CUSTOM_ENTITIES:
        from .customization import columns as custom_columns
        spec += [('cf_' + k, title, CUSTOM_TYPES.get(kind, 'text')) for k, title, kind in custom_columns(db, obj.tenant_id, CUSTOM_ENTITIES[key])]
    return [AITableColumn(id=obj.id + ':' + k, tenant_id=obj.tenant_id, table_id=obj.id, key=k, title=title, type=kind,
                         config={}, position=i, width=160, hidden=False, version=1)
            for i, (k, title, kind) in enumerate(spec)]


def with_custom(db, tenant, entity, rows):
    """Add own field values as cf_<key> cells (yes/no as text)."""
    from .customization import raw_values
    found = raw_values(db, tenant, entity, [r['id'] for r in rows])
    for row in rows:
        for k, value in found.get(row['id'], {}).items():
            row['cf_' + k] = ('да' if value else 'нет') if isinstance(value, bool) else value
    return rows


def kopecks(value):
    return None if value is None else int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def period(filters):
    from datetime import date
    until = today(); since = until - timedelta(days=29)
    for f in filters:
        if f.key != 'day': continue
        try: value = date.fromisoformat(f.value)
        except (TypeError, ValueError): continue
        if f.op in ('eq', 'gte', 'gt'): since = value
        if f.op in ('eq', 'lte', 'lt'): until = value
    if since > until or (until - since).days > 366: raise HTTPException(422, 'Период источника — до 367 дней')
    return since, until


def load(db, user, key, since, until):
    from . import money_v2, cash_ledger, stock_v2, reviews_v2
    tenant = user['tenant_id']
    if key == 'products':
        from .product_cost_history import DatedCosts
        skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant).order_by(SKU.code)))
        costs = DatedCosts(db, tenant, [s.id for s in skus]) if 'finance.read' in permissions(user) else None
        return with_custom(db, tenant, 'product', [{'id': s.id, 'code': s.code, 'name': s.name, 'status': s.status,
                 'cost': kopecks(costs.value(s, today())) if costs else None} for s in skus])
    if key == 'sales':
        from ..marketplace_work_models import MarketplaceFact as Fact
        accounts = money_v2.accounts_of(db, tenant)
        offers, skus, photos = money_v2.catalog(db, tenant)
        groups = {}
        for aid, external, day, category, amount, quantity in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.category,
                func.sum(Fact.amount), func.sum(Fact.quantity)).where(Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.day >= since,
                Fact.day <= until).group_by(Fact.account_id, Fact.external_sku, Fact.day, Fact.category)):
            account = accounts.get(aid)
            if account is None: continue
            identity = money_v2.row_key(offers, skus, account, external)
            gid = (identity, str(day), account.provider)
            item = groups.setdefault(gid, {**money_v2.row_head(identity, offers, skus, photos, account, external),
                      'id': ':'.join(gid), 'day': str(day), 'provider': account.provider, 'revenue': None, 'units': None, 'returns': None})
            if amount is not None: item['revenue'] = (item['revenue'] or 0) + (-1 if category == 'return' else 1) * kopecks(abs(amount))
            field = 'returns' if category == 'return' else 'units'
            if quantity is not None: item[field] = (item[field] or 0) + abs(quantity)
        return list(groups.values())
    if key == 'stocks':
        return [{**p, 'id': p['id'] + ':' + p['provider'], 'available': p['available'] if p.get('quantity_complete') else None}
                for p in stock_v2.overview(db, user)['products']]
    if key == 'finance':
        return [{**p, 'id': p['account_id'], **{f: kopecks(p[f]) if p['complete'] and (f != 'payout' or p.get('payout_known', True)) else None
                 for f in ('revenue', 'payout', 'fees')}} for p in money_v2.finance(db, user, since, until)['providers']]
    if key == 'expenses':
        from ..opex_models import OpexEntry
        rows = db.scalars(cash_ledger.visible_query(db, user).where(OpexEntry.direction == 'out', OpexEntry.day >= since,
                               OpexEntry.day <= until).order_by(OpexEntry.day, OpexEntry.id))
        return with_custom(db, user['tenant_id'], 'expense',
                           [{'id': r.id, 'day': str(r.day), 'category': r.category, 'amount': kopecks(r.amount), 'note': r.note} for r in rows])
    if key == 'reviews':
        result = reviews_v2.overview(db, user, start=since, end=until, include_items=True)
        # overview separates answered and open items for its screen.
        return result['items']
    return []


def filtered(items, filters, sorts, cols):
    from .ai_tables import normalize
    by_key = {c.key: c for c in cols}
    for f in filters:
        if f.key not in by_key: raise HTTPException(422, 'Неизвестная колонка фильтра')
        col = by_key[f.key]
        if f.op == 'in':
            if not isinstance(f.value, list) or len(f.value) > 100: raise HTTPException(422, 'Некорректный список фильтра')
            target = [normalize(col, v) for v in f.value]
        else: target = normalize(col, f.value)
        def matches(row):
            value = row.get(f.key)
            if f.op == 'empty': return value is None
            if f.op == 'not_empty': return value is not None
            if value is None: return f.op == 'eq' and target is None
            left, right = value, target
            if col.type in ('money', 'number', 'percent') and f.op != 'in' and target is not None: left, right = Decimal(str(value)), Decimal(str(target))
            if col.type in ('formula', 'lookup') and f.op not in ('in', 'contains') and target is not None:
                try: left, right = Decimal(str(value)), Decimal(str(target))
                except (InvalidOperation, ValueError): left, right = str(value), str(target)
            if f.op == 'eq': return left == right
            if f.op == 'ne': return left != right
            if f.op == 'in': return str(value) in [str(v) for v in target]
            if f.op == 'contains': return str(target).casefold() in str(value).casefold()
            if right is None: return False
            if f.op == 'gt': return left > right
            if f.op == 'gte': return left >= right
            if f.op == 'lt': return left < right
            return left <= right
        items = [r for r in items if matches(r)]
    items = sorted(items, key=lambda r: (r.get('__position', 0), r['__row_id'] if '__row_id' in r else r['id']))
    for s in reversed(sorts):
        if s.key not in by_key: raise HTTPException(422, 'Неизвестная колонка сортировки')
        col = by_key[s.key]
        known = [r for r in items if r.get(s.key) is not None]
        def sort_key(row):
            v = row[s.key]
            if col.type in ('formula', 'lookup'):
                try: return (0, Decimal(str(v)))
                except (InvalidOperation, ValueError): return (1, str(v))
            return Decimal(str(v)) if col.type in ('money', 'number', 'percent') else str(v)
        items = sorted(known, key=sort_key, reverse=s.direction == 'desc') + [r for r in items if r.get(s.key) is None]
    return items


def get_rows(db, user, obj, filters, sorts, limit, cursor, since=None, until=None, only_attention=False):
    from .ai_tables import digest, offset_cursor, encode_cursor
    from .cash_ledger import can_payroll
    key = obj.id.removeprefix('system:'); require_source(user, key)
    default_since, default_until = period(filters)
    since, until = since or default_since, until or default_until
    if since > until or (until - since).days > 366: raise HTTPException(422, 'Период источника — до 367 дней')
    cache_key = (str(db.bind.url.render_as_string(hide_password=True)), id(db.bind), user['tenant_id'], user['id'],
                 tuple(sorted(permissions(user))), can_payroll(db, user), key, str(since), str(until))
    cached = CACHE.get(cache_key)
    stamp = time.monotonic()
    if cached is None or stamp - cached[0] >= TTL:
        cached = (stamp, deepcopy(load(db, user, key, since, until)))
        CACHE[cache_key] = cached; CACHE.move_to_end(cache_key)
        while len(CACHE) > 64: CACHE.popitem(last=False)
    cols = system_columns(obj, db)
    items = filtered(deepcopy(cached[1]), filters, sorts, cols)
    signals = []
    if items:
        marker = system_attention(db, user, key, since, until)
        signals = [marker(row) for row in items]
    attention_total = sum(signal is not None for signal in signals)
    marked_rows = [(position, row, signal) for position, (row, signal) in enumerate(zip(items, signals))
                   if not only_attention or signal]
    scope = [obj.id, cached[0], [f.model_dump() for f in filters], [s.model_dump() for s in sorts]]
    if only_attention:
        scope.append([r['id'] for _, r, _ in marked_rows])
    fingerprint = digest(scope)
    offset = offset_cursor(cursor, fingerprint)
    selected = marked_rows[offset:offset + limit]
    return {'items': [{'id': r['id'], 'attention': signal, 'cells': {c.key: r.get(c.key) for c in cols}, 'version': 1, 'position': position,
                       'missing': {c.key: 'нет данных: поле отсутствует, доступ ограничен или загрузка неполна' for c in cols if r.get(c.key) is None}}
                      for position, r, signal in selected],
            'attention_total': attention_total,
            'next_cursor': encode_cursor({'q': fingerprint, 'offset': offset + limit}) if len(marked_rows) > offset + limit else None,
            'version': 1, 'reason': 'нет данных: источник ещё не загружен или строки не прошли фильтр' if not marked_rows else None}


def check_lookup_field(user, column, field):
    if column is None: raise HTTPException(422, 'Нет колонки связи')
    target = column.config['target']
    fields = {'product': {'name', 'status', 'cost', 'sales_30'}, 'sku': {'name', 'status', 'cost', 'sales_30'},
              'supplier': {'name', 'status'}, 'employee': {'name', 'role', 'active'}}
    if target != 'row' and field not in fields[target]: raise HTTPException(422, 'Поле lookup не поддерживается')
    right = 'finance.read' if field == 'cost' and target in ('product', 'sku') else 'marketplace_reports.read' if field == 'sales_30' and target in ('product', 'sku') else None
    if right and right not in permissions(user): raise HTTPException(403, 'Недостаточно прав на поле lookup')


def linked_object(db, user, column, identity):
    from .ai_tables import table, owned, Row, allowed
    allowed(user)
    target = column.config['target']
    if target in ('product', 'sku'):
        from .calculation_center import product
        return product(db, user, identity)
    if target == 'row':
        obj = table(db, user, column.config['table_id'])
        return owned(db, Row, obj, identity)
    from ..workspace_models import Employee, Supplier
    right = 'suppliers.read' if target == 'supplier' else 'team.read'
    if right not in permissions(user): raise HTTPException(403, 'Нет доступа к связанному объекту')
    model = Supplier if target == 'supplier' else Employee
    row = db.scalar(select(model).where(model.tenant_id == user['tenant_id'], model.id == identity))
    if row is None: raise HTTPException(404, 'Связанный объект не найден')
    return row


def lookup(db, user, column, field, value, stack):
    if value is None or column is None: return None
    check_lookup_field(user, column, field)
    values = value if column.config.get('multiple') else [value]
    result = []
    for identity in values:
        obj = linked_object(db, user, column, identity)
        if column.config['target'] in ('sku', 'product') and field == 'cost':
            from .product_cost_history import DatedCosts
            out = kopecks(DatedCosts(db, user['tenant_id'], [obj.id]).value(obj, today()))
        elif column.config['target'] in ('sku', 'product') and field == 'sales_30':
            from .money_v2 import sales
            report = sales(db, user, today() - timedelta(days=30), today() - timedelta(days=1))
            out = next((p['revenue'] for p in report['products'] if p['id'] == obj.id), None) if report['complete'] else None
            out = kopecks(out)
        elif column.config['target'] == 'row':
            from .ai_tables import table, columns, computed
            target = table(db, user, column.config['table_id'])
            if len(stack) > 15: raise HTTPException(422, 'Циклический lookup')
            cells, _ = computed(db, user, target, columns(db, target), obj.cells, stack)
            out = cells.get(field)
        else: out = getattr(obj, field, None)
        result.append(out)
    return result if column.config.get('multiple') else result[0]


def system_attention(db, user, key, since, until):
    from datetime import datetime, time, timezone
    from ..models import now
    from . import attention_rules as rules, dd2_attention, reports_v3
    from ..report_schemas import ReportPeriod

    settings = rules.read(db, user)
    if key == 'stocks':
        return lambda row: rules.evaluate(settings, 'stock', row['available'])
    if key == 'reviews':
        instant = now()
        return lambda row: dd2_attention.feedback(settings, {
            'status': row['status'], 'answered': bool(row.get('answer')) or row['status'] == 'answered',
            'created_at': datetime.combine(datetime.fromisoformat(row['day']).date(), time.min, tzinfo=timezone.utc),
        }, instant)
    if key == 'sales':
        before = reports_v3.previous_period(ReportPeriod(since=since, until=until), 'previous_period')
        previous = {(r['id'].rsplit(':', 2)[0], r['provider'], r['day']): r
                    for r in load(db, user, key, before.since, before.until)}

        def mark(row):
            day = datetime.fromisoformat(row['day']).date()
            old = previous.get((row['id'].rsplit(':', 2)[0], row['provider'], str(before.since + (day - since))))
            if old:
                return dd2_attention.strongest(rules.metric_attention(
                    settings, metric, Decimal(row[metric]) if row[metric] is not None else None,
                    Decimal(old[metric]) if old[metric] is not None else None)
                    for metric in ('revenue', 'units'))
        return mark
    return lambda row: None
