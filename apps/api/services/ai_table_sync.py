"""T24 refreshing sources (P1-5): a working table over a source of the platform.

`binding = {target: 'source_sync', source, permissions, payroll, since_days, schedule: manual|daily,
auto_run, last_synced_at, last_result, last_error}`. A refresh adds new source rows and updates the
cells of source columns (`config.source_field`) by the hidden key column `src_id`; columns of people
and AI columns are never touched. An accepted AI value whose input changed becomes «устарело»
(`RowOut.stale`). Rows a person deleted are not brought back. Old rows outside the period stay.
"""
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import func, select
from ..ai_job_models import AIJob
from ..ai_table_models import AITable as Table, AITableColumn as Column, AITableRow as Row
from ..models import SKU, now
from ..security import permissions
from . import ai_tables as tables, ai_table_sources as sources
from .audit import log
from .marketplace_reports import today
from .pii_scrubbing import scrub

KEY = 'src_id'
# Catch-all articles where a precise one is usually missing: «Разнести по статьям» also offers these rows.
GENERIC_ARTICLES = ('services',)
CUSTOMER_TEXT = 'customer_text'
# Marketplace imports store a rating-only review as this placeholder; it is not text to analyse.
PLACEHOLDERS = {'Без текста'}
MSK = ZoneInfo('Europe/Moscow')
DAILY_HOUR = 6           # daily refresh after 06:00 MSK, once per calendar day
AUTO_JOBS = 2            # auto-run: at most this many AI jobs per column per refresh
AUTO_SKIP_USED = 0.6     # auto-run is skipped once the organisation used 60 % of its daily AI limit

# Sources only templates read (system sources come from ai_table_sources.SOURCES).
# key -> (title, rights, financial, payroll-sensitive, default period in days, [(field, title, type, extra config)])
EXTRA = {
    'expenses_unassigned': ('Расходы без статьи', ('finance.read',), True, True, 90, [
        ('day', 'Дата', 'date', {}), ('amount', 'Сумма', 'money', {'data_class': 'finance'}),
        ('counterparty', 'Контрагент', 'text', {}), ('note', 'Назначение платежа', 'text', {}),
        ('label', 'Метка из выписки', 'text', {}), ('current', 'Статья сейчас', 'text', {})]),
    'catalog_cards': ('Карточки товаров', ('catalog.read',), False, False, None, [
        ('code', 'Код SKU', 'text', {}), ('name', 'Название сейчас', 'text', {}), ('category', 'Категория', 'text', {}),
        ('brand', 'Бренд', 'text', {}), ('weight', 'Масса нетто, г', 'number', {}), ('ingredients', 'Состав', 'text', {})]),
    'product_costs': ('Себестоимость товаров', ('catalog.read', 'finance.read'), True, False, None, [
        ('code', 'Код SKU', 'text', {}), ('name', 'Товар', 'text', {}), ('status', 'Статус', 'text', {}),
        ('cost', 'Себестоимость, ₽', 'number', {'permission': 'finance.read'}),
        ('previous', 'Прошлая себестоимость, ₽', 'number', {'permission': 'finance.read'}),
        ('change', 'Изменение, %', 'number', {'permission': 'finance.read'}),
        ('days', 'Дней без изменений', 'number', {}), ('versions', 'Изменений за год', 'number', {})]),
}
# Review text is buyer-written: masked on the way in (e-mail, phones, signed names/addresses).
SYSTEM_EXTRA = {('reviews', 'text'): {'data_class': CUSTOMER_TEXT}, ('reviews', 'name'): {}}


def spec(source):
    """(title, rights, financial, payroll, since_days, columns) of a source a table can refresh from."""
    if source in EXTRA: return EXTRA[source]
    if source not in sources.SOURCES: raise HTTPException(404, 'Источник не найден')
    title, right, cols = sources.SOURCES[source]
    if source == 'reviews':
        cols = [('day', 'Дата', 'date'), ('code', 'Код SKU', 'text'), ('name', 'Товар', 'text'), ('rating', 'Оценка', 'number'),
                ('text', 'Текст отзыва', 'text')]
    financial = right == 'finance.read'
    return (title, (right,), financial, source == 'expenses', 90 if source in ('reviews', 'sales', 'expenses') else None,
            [(k, t, kind, dict(SYSTEM_EXTRA.get((source, k), {}))) for k, t, kind in cols])


def readable(user, source):
    try: return set(spec(source)[1]) <= permissions(user)
    except HTTPException: return False


def binding_for(db, user, source, schedule='manual', since_days=None, extra_rights=()):
    from .cash_ledger import can_payroll
    title, rights, financial, payroll, default_days, _ = spec(source)
    if not set(rights) <= permissions(user): raise HTTPException(403, 'Недостаточно прав на источник')
    needed = list(dict.fromkeys([*rights, *(['finance.read'] if financial else []), *extra_rights]))
    return {'target': 'source_sync', 'source': source, 'source_title': title, 'permissions': needed,
            'payroll': bool(payroll and can_payroll(db, user)), 'since_days': since_days or default_days,
            'schedule': schedule, 'auto_run': False, 'roles': list(user.get('roles') or []),
            'last_synced_at': None, 'last_result': None, 'last_error': None}


def source_columns(source, cols=None, start=1):
    """Hidden key column plus the source's columns; every source column remembers its source field."""
    result = [Column(key=KEY, title='Код в источнике', type='text', config={'source_field': 'id'}, position=0, width=120, hidden=True)]
    for index, (field, title, kind, extra) in enumerate(cols if cols is not None else spec(source)[5], start):
        result.append(Column(key=field, title=title, type=kind, config={'source_field': field, **extra}, position=index,
                             width=320 if field in ('text', 'note', 'ingredients') else 160, hidden=False))
    return result


def kopecks(value):
    return None if value is None else int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def rubles(value):
    return None if value is None else str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def period(binding):
    days = binding.get('since_days') or 30
    until = today()
    return until - timedelta(days=days - 1), until


def load(db, user, source, since, until):
    """Source rows with an `id`, read with the reader's rights (cost only with finance.read, payroll only with the grant)."""
    tenant = user['tenant_id']
    if source == 'expenses_unassigned':
        from sqlalchemy import or_
        from ..opex_models import OpexEntry as Entry
        from .cash_ledger import visible_query
        rows = db.scalars(visible_query(db, user).where(Entry.direction == 'out', Entry.planned.is_(False), Entry.day >= since,
                          Entry.day <= until, or_(Entry.kind == 'unclassified', Entry.review.is_(True), Entry.category_code.in_(GENERIC_ARTICLES)))
                          .order_by(Entry.day, Entry.id))
        from .cash_categories import spec as article
        names = {}
        def current(code):
            if code and code not in names: names[code] = (article(db, tenant, code) or {}).get('name') or code
            return names.get(code) if code else None
        return [{'id': r.id, 'day': str(r.day), 'amount': kopecks(r.amount), 'counterparty': r.counterparty or None,
                 'note': r.note or None, 'label': r.category or None, 'current': current(r.category_code)} for r in rows]
    if source == 'catalog_cards':
        from ..food_models import FoodSpecification as Food
        skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant).order_by(SKU.code)))
        food = {f.sku_id: f for f in db.scalars(select(Food).where(Food.tenant_id == tenant))}
        def weight(f):
            return None if f is None or f.net_weight_g is None else format(Decimal(f.net_weight_g).normalize(), 'f')
        return [{'id': s.id, 'code': s.code, 'name': s.name, 'category': s.category or None, 'brand': s.brand or None,
                 'weight': weight(food.get(s.id)), 'ingredients': ((food.get(s.id).ingredients or '')[:1000] or None) if food.get(s.id) else None}
                for s in skus]
    if source == 'product_costs':
        from ..calculation_models import ProductCostVersion as Version
        from .product_cost_history import DatedCosts
        skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant).order_by(SKU.code)))
        costs = DatedCosts(db, tenant, [s.id for s in skus])
        year = today() - timedelta(days=365)
        changes = dict(db.execute(select(Version.sku_id, func.count()).where(Version.tenant_id == tenant, Version.state == 'confirmed',
                                  Version.effective_on >= year).group_by(Version.sku_id)).all())
        result = []
        for s in skus:
            versions = costs.rows.get(s.id) or []
            current = costs.value(s, today())
            known = [v for v in versions if v.effective_on <= today()]
            previous = known[-2].unit_cost if len(known) >= 2 else None
            change = None
            if current is not None and previous not in (None, 0):
                change = str(((Decimal(current) - Decimal(previous)) / Decimal(previous) * 100).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))
            result.append({'id': s.id, 'code': s.code, 'name': s.name, 'status': s.status, 'cost': rubles(current),
                           'previous': rubles(previous), 'change': change,
                           'days': str((today() - known[-1].effective_on).days) if known else None,
                           'versions': str(changes.get(s.id, 0))})
        return result
    if source in sources.SOURCES:
        sources.require_source(user, source)
        return sources.load(db, user, source, since, until)
    raise HTTPException(404, 'Источник не найден')


def convert(col, value):
    if value is None or value == '': return None
    if col.type == 'text':
        value = str(value)[:10000]
        if value.strip() in PLACEHOLDERS: return None
        if col.config.get('data_class') == CUSTOMER_TEXT: value = scrub(value[:32768]).text[:10000]
    try: return tables.normalize(col, value)
    except HTTPException: return None


def check(db, user, obj):
    binding = obj.binding or {}
    if binding.get('target') != 'source_sync': raise HTTPException(422, 'Таблица не обновляется из источника')
    if not set(binding.get('permissions') or []) <= permissions(user) or not readable(user, binding['source']):
        raise HTTPException(403, 'Недостаточно прав на источник таблицы')
    if binding.get('payroll'):
        from .cash_ledger import can_payroll
        if not can_payroll(db, user): raise HTTPException(403, 'Нет зарплатного допуска для этой таблицы')
    return binding


def sync(db, user, obj, items=None):
    """Upsert source rows; returns counts. One change id, so a refresh can be undone as a whole."""
    binding = check(db, user, obj)
    if items is None:
        since, until = period(binding)
        items = load(db, user, binding['source'], since, until)
    cols = tables.columns(db, obj)
    fields = [(c, c.config['source_field']) for c in cols if c.config.get('source_field') and c.key != KEY]
    rows = list(db.scalars(select(Row).where(Row.tenant_id == obj.tenant_id, Row.table_id == obj.id)))
    by_source = {}
    for row in rows:
        if row.cells.get(KEY): by_source.setdefault(row.cells[KEY], row)
    active = sum(r.deleted_at is None for r in rows)
    fresh, updated, seen = [], [], set()
    required = [c for c, field in fields if field in (binding.get('require') or [])]
    # Newest first: «Проба на 5 строках» takes the first rows, and they should be today's, not the oldest.
    for item in sorted(sorted(items, key=lambda i: str(i['id'])), key=lambda i: str(i.get('day') or ''), reverse=True):
        identity = str(item['id'])[:10000]
        if identity in seen: continue
        seen.add(identity)
        values = {KEY: identity, **{c.key: convert(c, item.get(field)) for c, field in fields}}
        row = by_source.get(identity)
        if row is None:
            if not any(values[c.key] is None for c in required): fresh.append(values)
            continue
        if row.deleted_at is not None: continue  # a person removed it; a refresh does not bring it back
        diff = {k: v for k, v in values.items() if row.cells.get(k) != v}
        if not diff: continue
        before = row.cells
        row.cells, _ = tables.computed(db, user, obj, cols, {**before, **diff})
        row.version += 1; row.updated_by = user['id']; row.updated_at = now()
        tables.history(db, user, obj, row, before, row.cells); updated.append(row)
    # Rows the source no longer has: marked, not deleted (a person decides). For a source read over a
    # sliding period only rows dated inside the current period count: older ones simply left the window.
    since, until = period(binding) if binding.get('since_days') else (None, None)
    gone_before = dict(binding.get('gone') or {})
    gone = {}
    for identity, row in by_source.items():
        if identity in seen or row.deleted_at is not None: continue
        day = str(row.cells.get('day') or '')[:10]
        if since and (not day or day < since.isoformat()): continue
        gone[row.id] = gone_before.get(row.id) or today().isoformat()
    if active + len(fresh) > tables.CAP:
        raise HTTPException(422, f'В таблице было бы больше {tables.CAP} строк; обновление не выполнено. Сократите период источника')
    position = max((r.position for r in rows), default=0)
    created = []
    for index, values in enumerate(fresh, 1):
        cells, _ = tables.computed(db, user, obj, cols, values)
        row = Row(id=str(uuid4()), tenant_id=obj.tenant_id, table_id=obj.id, cells=cells, position=position + index,
                  created_by=user['id'], updated_by=user['id'], version=1)
        db.add(row); created.append(row)
    db.flush()
    for row in created:
        tables.history(db, user, obj, row, {}, row.cells); tables.row_event(db, user, obj, row, 'created')
    stamp = now().isoformat()
    result = {'added': len(created), 'updated': len(updated), 'total': active + len(created), 'gone': len(gone), 'synced_at': stamp}
    obj.binding = {**binding, 'last_synced_at': stamp, 'last_result': result, 'last_error': None, 'gone': gone}
    resolve_failure(db, obj)
    tables.changed(db, user, obj, [r.id for r in created + updated], 'source_synced')
    log(db, user, 'table.source_synced', {'table_id': obj.id, 'source': binding['source'], 'added': len(created), 'updated': len(updated)})
    return {**result, 'change_id': tables.change_id(db), 'auto_jobs': 0}


def settings(db, user, obj, body):
    binding = check(db, user, obj)
    tables.version(obj, body.version)
    values = body.model_dump(exclude={'version'}, exclude_unset=True)
    obj.binding = {**binding, **values}
    tables.changed(db, user, obj, kind='source_settings')
    return obj


def used_today(db, tenant):
    since = now() - timedelta(days=1)
    return db.scalar(select(func.count()).select_from(AIJob).where(AIJob.tenant_id == tenant, AIJob.created_at >= since)) or 0


def auto_run(db, user, obj, added):
    """Auto-run AI on new rows: empty cells only, a few jobs per column, inside the tables' daily share."""
    from . import ai_jobs, ai_table_ai as ai
    from ..ai_table_schemas import AIRun
    if not added or not (obj.binding or {}).get('auto_run'): return 0
    if used_today(db, obj.tenant_id) >= ai_jobs.daily_limit() * AUTO_SKIP_USED: return 0
    started = 0
    for col in [c for c in tables.columns(db, obj) if c.type == 'ai']:
        room = ai.capacity(db, obj.tenant_id)
        if room <= 0: break
        try:
            with db.begin_nested():
                runs = ai.enqueue(db, user, obj, AIRun(column=col.key, scope='empty', max_jobs=min(AUTO_JOBS, room)))
        except HTTPException: continue
        started += len({r.batch_id for r in runs if r.status == 'queued'})
    return started


def refresh(db, user, obj):
    result = sync(db, user, obj)
    result['auto_jobs'] = auto_run(db, user, obj, result['added'])
    return result


def due(db, at=None):
    """Runner tick: daily tables refresh once per Moscow day after 06:00 with the owner's current rights."""
    from .ai_table_ai import fresh_user
    at = at or now()
    local = at.astimezone(MSK)
    if local.hour < DAILY_HOUR: return 0
    done = 0
    candidates = [t for t in db.scalars(select(Table).where(Table.deleted_at.is_(None)).limit(5000))
                  if (t.binding or {}).get('target') == 'source_sync' and t.binding.get('schedule') == 'daily']
    for obj in candidates:
        binding = obj.binding
        last = binding.get('last_synced_at') or binding.get('last_attempt_at')
        if last and datetime.fromisoformat(last).astimezone(MSK).date() >= local.date(): continue
        identity = {'id': obj.owner, 'tenant_id': obj.tenant_id, 'roles': binding.get('roles') or [], 'demo': False}
        try:
            with db.begin_nested():
                user = fresh_user(db, identity)
                target = tables.table(db, user, obj.id, True, True)
                tables.new_change(db)
                refresh(db, user, target)
            done += 1
        except HTTPException as exc:
            detail = exc.detail.get('message') if isinstance(exc.detail, dict) else exc.detail
            obj.binding = {**binding, 'last_attempt_at': at.isoformat(), 'last_error': f'Обновление пропущено: {detail}'[:500]}
            notify_failure(db, obj, obj.binding['last_error'])
        db.commit()
    return done


FAILED_KIND = 'table.refresh_failed'


def notify_failure(db, obj, text):
    """Bell notice for the table owner when the daily refresh was skipped; one notice per table, re-raised each day."""
    from ..models import Notification
    from sqlalchemy.exc import SQLAlchemyError
    title = f'ИИ-таблица «{obj.name}» не обновилась'[:250]
    try:
        with db.begin_nested():
            notice = db.scalar(select(Notification).where(Notification.tenant_id == obj.tenant_id, Notification.kind == FAILED_KIND,
                                                          Notification.object_ref == obj.id, Notification.role == 'personal'))
            if notice is None:
                db.add(Notification(tenant_id=obj.tenant_id, kind=FAILED_KIND, object_ref=obj.id, role='personal', subject=obj.owner,
                                    title=title, created_at=now(), last_event_at=now()))
            else:
                notice.title, notice.subject, notice.resolved_at = title, obj.owner, None
                notice.event_count, notice.last_event_at = notice.event_count + 1, now()
    except SQLAlchemyError:
        import logging
        logging.getLogger(__name__).warning('table %s: refresh failure notice not written', obj.id, exc_info=True)


def resolve_failure(db, obj):
    from ..models import Notification
    for notice in db.scalars(select(Notification).where(Notification.tenant_id == obj.tenant_id, Notification.kind == FAILED_KIND,
                                                        Notification.object_ref == obj.id, Notification.resolved_at.is_(None))):
        notice.resolved_at = now()
