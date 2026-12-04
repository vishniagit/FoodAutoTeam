"""P6 projections of the existing ledger and monthly P&L, without new accounting."""
from copy import deepcopy
from decimal import Decimal

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from ..opex_models import OpexEntry
from ..pnl_schemas import PnlSave
from . import cash_ledger, pnl, pnl_management


def ordered(value):
    """JSONB changes object-key order; keep raw and snapshot wire bytes stable."""
    if isinstance(value, dict):
        return {key: ordered(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [ordered(item) for item in value]
    return value


def monthly(db, user, month):
    result = deepcopy(pnl.report(db, user, month))
    # Preserve the core's known values; partial totals never masquerade as final.
    for row in result['rows']:
        row['draft_amount'] = row['amount']
    result['waterfall'] = [
        {'code': r['code'], 'label': r['label'],
         'amount': pnl.money(Decimal(r['amount']) * r['sign']) if r['amount'] is not None else None,
         'complete': r['complete']}
        for r in result['rows'] if r.get('contributing', True)
    ]
    result['history'] = pnl_management.changes(db, user, month)['items']
    return jsonable_encoder(result)


def source_month(db, user, month):
    """Reuse the existing month snapshot across finance screens; plans stay live."""
    if not user['id'].startswith('local:'):
        return pnl.report(db,user,month)
    from .platform_snapshots import read
    result=read(db,user,'pnl_month',{'month':month},lambda: monthly(db,user,month))
    book=pnl.owned(db,user['tenant_id'],pnl.month_dates(month)[0])
    if book and book.version!=result['version']:
        return pnl.report(db,user,month)
    pnl.overlay(db,user,book,result)
    return result


def screen(db, user, months, *, snapshots=False):
    values = months.split(',')
    if not 1 <= len(values) <= 12 or len(set(values)) != len(values):
        raise HTTPException(422, 'Выберите от 1 до 12 разных месяцев')
    for month in values:
        pnl.month_dates(month)
    if snapshots:
        from .platform_snapshots import identity, read, refresh
        items = [read(db, user, 'pnl_month', {'month': month}, lambda month=month: monthly(db, user, month))
                 for month in sorted(values)]
        # Preserve a successful edit while a newer durable snapshot is queued.
        for index, item in enumerate(items):
            book = pnl.owned(db, user['tenant_id'], pnl.month_dates(item['month'])[0])
            if book and book.version != item['version']:
                params = {'month': item['month']}
                if refresh(db.get_bind(), identity(db, user, 'pnl_month', params)[0]):
                    db.expire_all()
                    items[index] = read(db, user, 'pnl_month', params, lambda: monthly(db, user, item['month']))
                else:
                    items[index] = monthly(db, user, item['month']) | {'computed_at': pnl.now(), 'refreshing': False}
    else:
        items = [monthly(db, user, month) for month in sorted(values)]
    items = deepcopy(items)
    for item in items:
        if item['status']=='draft' and 'excluded' not in item:
            from .pnl_sources import draft_exclusions
            item.update(draft_exclusions(db,user,*pnl.month_dates(item['month'])))
        item['waterfall_groups'] = waterfall_groups(item)
    deviations = []
    row_deviations = []
    for previous, current in zip(items, items[1:]):
        old_rows = {r['code']: r for r in previous['rows']}
        for row in current['rows']:
            before = old_rows.get(row['code'], {})
            a, b = row['amount'], before.get('amount')
            delta = Decimal(a) - Decimal(b) if a is not None and b is not None else None
            percent = delta / abs(Decimal(b)) * 100 if delta is not None and Decimal(b) else None
            row_deviations.append({'month': current['month'], 'previous_month': previous['month'], 'code': row['code'],
                'amount': pnl.money(delta), 'percent': pnl.money(percent),
                'complete': row['complete'] and before.get('complete', False),
                'reason': 'Нет данных для сравнения' if delta is None else 'Нулевая база сравнения' if percent is None else None})
        old = {r['key']: r for r in previous['totals']}
        for row in current['totals']:
            before = old.get(row['key'], {})
            a, b = row['draft_amount'], before.get('draft_amount')
            known = row.get('known_count', 0) and before.get('known_count', 0)
            delta = Decimal(a) - Decimal(b) if known and a is not None and b is not None else None
            percent = delta / abs(Decimal(b)) * 100 if delta is not None and Decimal(b) else None
            deviations.append({'month': current['month'], 'previous_month': previous['month'], 'code': row['key'],
                'amount': pnl.money(delta), 'percent': pnl.money(percent),
                'complete': row['complete'] and before.get('complete', False),
                'reason': 'Нет данных для сравнения' if delta is None else 'Нулевая база сравнения' if percent is None else None})
    return ordered({'months': items, 'deviations': deviations, 'row_deviations': row_deviations,
            'computed_at': min((m['computed_at'] for m in items), default=None) if snapshots else None,
            'refreshing': any(m.get('refreshing', False) for m in items)})


WATERFALL_GROUPS = [('revenue', 'Выручка', {'revenue'}), ('costs', 'Себестоимость', {'goods'}),
              ('marketplaces', 'Площадки', {'marketplace', 'promotion'}),
              ('company', 'Компания', {'company', 'depreciation', 'financing'})]


def waterfall_groups(item):
    """P1 chart stages, using exactly the before-tax contribution boundary."""
    total = next((t for t in item['totals'] if t['key'] == 'before_tax'), None)
    if total is None:
        return []
    result = []
    for code, label, kinds in WATERFALL_GROUPS:
        selected = [r for r in item['rows'] if r['code'] in total['row_codes'] and r['group'] in kinds and r.get('contributing', True)]
        known = [Decimal(r['amount']) * r['sign'] for r in selected if r['amount'] is not None]
        result.append({'code': code, 'label': label, 'amount': pnl.money(sum(known, Decimal(0))) if known else None,
                       'complete': bool(selected) and all(r['complete'] for r in selected)})
    result.append({'code': 'result', 'label': 'Результат', 'amount': total['amount'] or (total['draft_amount'] if total['known_count'] else None), 'complete': total['complete']})
    return result


def manual(db, user, month, code, body):
    if body.code and body.code != code:
        raise HTTPException(422, 'Код строки не совпадает с адресом')
    current = pnl.report(db, user, month)
    payload = body.model_dump(exclude={'version', 'source_hash'})
    payload['code'] = code
    # Do not update settings or other rows from a stale client copy.
    saved = pnl.save(db, user, month, PnlSave(version=body.version, source_hash=body.source_hash,
        settings=current['settings'], lines=[payload]))
    return monthly(db, user, saved['month'])


def custom_articles(db, user, month, body):
    """Replace the month's own P&L articles; other lines and settings stay as saved."""
    current = pnl.report(db, user, month)
    saved = pnl.save(db, user, month, PnlSave(version=body.version, source_hash=body.source_hash,
        settings=current['settings'], lines=[], custom_articles=body.items))
    return monthly(db, user, saved['month'])


def closing(data):
    groups = [
        ('sources', 'Загрузка источников', {'sales', 'returns', 'other_income', 'normalization', 'reconciliation'}),
        ('costs', 'Себестоимость', {'cogs'}),
        ('marketplace', 'Расходы площадок', {'marketplace_costs', 'compensation'}),
        ('advertising', 'Реклама', {'advertising', 'self_buyouts'}),
        ('company', 'Команда и офис', {'company_opex'}),
        ('execution', 'Фулфилмент, доставка и списания', {'fulfillment', 'delivery', 'writeoffs', 'delivery_policy'}),
        ('financing', 'Амортизация и проценты', {'depreciation', 'interest'}),
        ('taxes', 'Налоги и НДС', {'taxes', 'vat_adjustment', 'tax_settings', 'tax_date'}),
        ('close', 'Сохранение и закрытие месяца', {'calendar'}),
    ]
    assigned = set().union(*(g[2] for g in groups))
    articles = {row['code'] for row in data.get('rows', ())}
    steps = []
    for code, label, keys in groups:
        blockers = [b for b in data['blockers'] if b['key'] in keys or
                    (code == 'close' and b['key'] not in assigned)]
        if code == 'close' and not data.get('version'):
            blockers.append({'key': 'form', 'title': 'Сначала сохраните форму месяца'})
        issues = [b['title'] for b in blockers]
        state = 'complete' if data['status'] == 'closed' or not issues else 'blocked'
        if code == 'close' and data['status'] != 'closed' and not issues:
            state = 'pending'
        steps.append({'code': code, 'label': label, 'state': state, 'issues': issues, 'sources': [
            {'key': b['key'], 'title': b['title'],
             'article': b['key'] if b['key'] in articles else None, 'provider': b.get('source_provider')}
            for b in blockers]})
    return {k: data[k] for k in ('month', 'status', 'version', 'source_hash')} | {
        'steps': steps, 'can_close': bool(data['can_close'] and data['version'] and data['status'] == 'draft' and data['can_transition'])}


def expenses(db, user, month, category, review, offset, limit, q='', kind='', direction='out', pnl_code=''):
    start, end = pnl.month_dates(month)
    accrual = func.coalesce(OpexEntry.period, OpexEntry.day)
    query = cash_ledger.visible_query(db, user).where(accrual >= start, accrual <= end)
    if direction:
        query=query.where(OpexEntry.direction==direction)
    if category:
        query = query.where(OpexEntry.category_code == category)
    if pnl_code:
        from types import SimpleNamespace
        from sqlalchemy import and_, or_, false
        from ..opex_models import CashCategory
        from .business_accrual import category_pnl
        catalog = {c.code: c for c in db.scalars(select(CashCategory).where(CashCategory.tenant_id == user['tenant_id']))}
        pairs = db.execute(cash_ledger.visible_query(db, user).with_only_columns(OpexEntry.kind, OpexEntry.category_code).distinct())
        matches = [and_(OpexEntry.kind == kind, OpexEntry.category_code == code) for kind, code in pairs
            if category_pnl(SimpleNamespace(kind=kind, category_code=code), catalog) == pnl_code]
        query = query.where(or_(*matches) if matches else false())
    if review is not None:
        query = query.where(OpexEntry.review == review)
    if kind:
        query = query.where(OpexEntry.kind == kind)
    if q:
        from .search import contains_text
        query = query.where(contains_text(db, [OpexEntry.note, OpexEntry.counterparty, OpexEntry.category], q))
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(OpexEntry.day.desc(), OpexEntry.id).offset(offset).limit(limit + 1)))
    total_review = db.scalar(select(func.count()).select_from(OpexEntry).where(
        OpexEntry.tenant_id == user['tenant_id'], OpexEntry.deleted_at.is_(None),
        accrual >= start, accrual <= end, OpexEntry.review.is_(True)))
    visible_review = db.scalar(select(func.count()).select_from(cash_ledger.visible_query(db, user).where(
        accrual >= start, accrual <= end, OpexEntry.review.is_(True)).subquery()))
    return {'items': [cash_ledger.present(r) for r in rows[:limit]], 'count': count, 'offset': offset,
            'hidden_count': max(0, total_review-visible_review), 'has_more': len(rows) > limit,
            'payroll_access': cash_ledger.can_payroll(db, user), 'since': start, 'until': end}



def edit_expense(db, user, identity, body):
    from ..domains.cash_ledger import Edit
    row = cash_ledger.owned(db, user, identity)
    values = cash_ledger.present(row)
    # Internal provenance and review state cannot be supplied by the caller.
    values = {k: v for k, v in values.items() if k in Edit.model_fields and k != 'id'}
    changes = body.model_dump(exclude={'version'}, exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise HTTPException(422, 'Пустое значение изменения недопустимо')
    values.update(changes, version=body.version)
    result = cash_ledger.write(db, user, Edit(**values), identity)
    from .platform_finance_input import invalidate
    invalidate(db, user)
    return cash_ledger.present(result)


def costs(db, user):
    from . import costs_v2, ai_tables
    from ..ai_table_models import AITable
    result = costs_v2.listing(db, user)
    for item in result['items']:
        missing = item['cost'] is None
        item['state'] = 'missing' if missing else 'confirmed' if item['cost_since'] else 'undated'
        item['reason'] = 'Себестоимость не указана' if missing else 'Не задана дата действия' if not item['cost_since'] else None
    tables = [ai_tables.table_out(t) for t in db.scalars(select(AITable).where(
        AITable.tenant_id == user['tenant_id'], AITable.deleted_at.is_(None), AITable.binding.is_not(None)))
        if (t.binding or {}).get('target') == 'product_costs' and ai_tables.can_access(t, user)]
    return {**result, 'tables': tables}


def source_history(db, user, identity):
    from ..models import Audit
    from . import finance_sources
    result = finance_sources.list_runs(db, user, identity)
    changes = db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'],
        Audit.action.in_(('finance.source_configured', 'finance.source_applied')),
        Audit.detail['source_id'].as_string() == identity).order_by(Audit.created_at.desc(), Audit.id.desc()).limit(100))
    result['changes'] = [{'id': a.id, 'action': a.action, 'created_at': a.created_at,
                          'version': a.detail.get('version')} for a in changes]
    return jsonable_encoder(result)


def payouts(db, user):
    from . import payout_register_v2, yandex_payments
    result = payout_register_v2.listing(db, user)
    for item in result['items']:
        item['open_amount'] = pnl.money(payout_register_v2.open_amount(item))
    # YM keeps bank orders, not the WB/Ozon settlement-period register. Preserve
    # that basis rather than inventing a settlement window or a bank receipt.
    for item in yandex_payments.orders(db, user['tenant_id']).values():
        account, number, day = item['key']
        amount = item['amount']
        received = item['received']
        conflict = item['conflict']
        state = 'conflict' if conflict else 'matched' if received == amount else 'partial' if received else 'waiting'
        result['items'].append({'key': ':'.join(('ym', account, number, day)), 'provider': 'ym', 'channel': 'Яндекс Маркет',
            'basis': 'bank_order', 'bank_order': number, 'since': day, 'until': day,
            'amount': None if conflict else pnl.money(amount), 'report_amount': pnl.money(amount), 'complete': not conflict,
            'received': None if conflict else pnl.money(received), 'difference': None if conflict or not received else pnl.money(received - amount),
            'state': state, 'state_name': {'conflict': 'Противоречивые поручения', 'matched': 'Сошлось', 'partial': 'Пришло частично', 'waiting': 'Ждём деньги'}[state],
            'open_amount': pnl.money(amount - received) if not conflict and state in ('waiting', 'partial') else '0.00',
            'receipt_ids': item['receipt_ids'], 'reason': 'Суммы строк одного поручения не совпадают' if conflict else None})
        if not conflict and state in ('waiting', 'partial'):
            result['summary']['expected_open'] = pnl.money(Decimal(result['summary']['expected_open']) + amount - received)
        if state == 'waiting':
            result['summary']['waiting'] += 1
        if conflict:
            result['summary']['mismatch'] += 1
    result['reason'] = None if result['items'] else 'Нет загруженных расчётных периодов и банковских поручений площадок'
    result['market_operations'] = yandex_payments.recent_operations(db, user['tenant_id'])
    return result
