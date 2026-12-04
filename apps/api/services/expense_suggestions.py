"""Deterministic, tenant/private scoped expense classification. No AI or network."""
from collections import Counter
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import select, or_, func
from ..opex_models import OpexEntry as Entry, CashRule
from . import cash_ledger as cash, cash_categories, cash_rules, cash_recurring, pnl
from .cash_import import normalize, digest
from .audit import log

PREFIX = 'expense:'


def rule_condition(rule):
    parts = rule.match_text.split(':', 2)
    return (parts[1], parts[2]) if len(parts) == 3 and parts[0] == 'expense' else None


def matches(condition, value, row):
    if condition == 'counterparty': return normalize(row.counterparty) == normalize(value)
    if condition == 'description': return bool(normalize(value)) and normalize(value) in normalize(row.note)
    if condition == 'account': return row.account == value
    return False


def matching_rule(db, tenant, *, counterparty='', description='', account=''):
    row = SimpleNamespace(counterparty=counterparty, note=description, account=account)
    rules = db.scalars(select(CashRule).where(CashRule.tenant_id == tenant,
        CashRule.match_text.startswith(PREFIX)).order_by(CashRule.id))
    priority = {'counterparty': 0, 'description': 1, 'account': 2}
    candidates = [r for r in rules if (c := rule_condition(r)) and matches(*c, row)]
    return min(candidates, key=lambda r: (priority.get(rule_condition(r)[0], 3), r.id), default=None)


def target(db, user, code, direction='out'):
    category = cash_categories.spec(db, user['tenant_id'], code)
    if not category or not category['active'] or category['kind'] == 'unclassified': return None
    if category['kind'] == 'salary' and not cash.can_payroll(db, user): return None
    return category if cash_categories.allows_direction(category, direction) else None


def suggest(db, user, row, use_ai=True):
    source = row.source or {}
    rule = cash_rules.resolve(db, user['tenant_id'], cash_rules.operation_label({'source': source, 'category': row.category}),
        row.direction, source.get('linked_source_id'), counterparty=row.counterparty)
    rule = rule or matching_rule(db, user['tenant_id'], counterparty=row.counterparty, description=row.note, account=row.account)
    if rule:
        category = target(db, user, rule.category_code, row.direction)
        # A private rule must not fall through and reveal its existence indirectly.
        if category is None or rule.kind != category['kind']: return None
        return {'category_code': category['code'], 'confidence': 1.0, 'source': 'rule',
            'explanation': f'По правилу «{cash_rules.decode(rule)["label"] or rule.match_text}»', 'rule_id': rule.id}
    before = row.day
    start = before.replace(year=before.year-1, day=min(before.day, 28)) if before.month == 2 else before.replace(year=before.year-1)
    history = list(db.scalars(cash.visible_query(db, user).where(Entry.id != row.id, Entry.day >= start,
        Entry.day <= before, Entry.planned.is_(False), Entry.review.is_(False), Entry.direction == row.direction)))
    for condition, value in (('counterparty', row.counterparty), ('description', normalize(row.note))):
        if not normalize(value): continue
        records = [r for r in history if (normalize(r.counterparty) == normalize(value) if condition == 'counterparty' else normalize(r.note) == value)]
        counts = Counter(r.category_code for r in records)
        if not counts: continue
        code, count = sorted(counts.items(), key=lambda c: (-c[1], c[0]))[0]
        if count >= 3 and Decimal(count) / Decimal(len(records)) >= Decimal('.7') and target(db, user, code, row.direction):
            return {'category_code': code, 'confidence': count/len(records), 'source': 'history',
                'explanation': f'Как в прошлый раз у контрагента {row.counterparty}: {count} из {len(records)}' if condition == 'counterparty'
                else f'По истории описания: {count} из {len(records)}'}
    templates = list(db.scalars(cash_recurring.visible(db, user)))
    templates = [r for r in templates if r.active and r.account == row.account and r.amount == row.amount
        and r.starts_on <= row.day <= r.ends_on and target(db, user, r.category_code, row.direction)]
    if templates and len({r.category_code for r in templates}) == 1:
        return {'category_code': templates[0].category_code, 'confidence': .9, 'source': 'recurring',
                'explanation': 'Сумма и счёт совпадают с регулярным платежом'}
    if use_ai:
        from .expense_ai import lookup
        return lookup(db, user, row)
    return None


def period_query(db, user, period):
    start, end = pnl.month_dates(period)
    return cash.visible_query(db, user).where(func.coalesce(Entry.period, Entry.day) >= start,
        func.coalesce(Entry.period, Entry.day) <= end, Entry.direction == 'out', Entry.planned.is_(False))


def needs_review():
    from ..opex_models import CashCategory
    custom = select(CashCategory.code).where(
        CashCategory.tenant_id == Entry.tenant_id, CashCategory.code == Entry.category_code,
    ).exists()
    unknown = ~func.coalesce(Entry.category_code, '').in_(cash_categories.CATEGORIES) & ~custom
    return or_(Entry.review.is_(True), Entry.kind == 'unclassified', unknown)


def selected(db, user, items):
    rows = [cash.owned(db, user, item.id) for item in items]
    if any(row.version != item.version for row, item in zip(rows, items)):
        raise HTTPException(409, 'Выбранные расходы изменились — обновите')
    if any(row.direction != 'out' for row in rows): raise HTTPException(422, 'Выберите расходы')
    return rows


def rule_preview(db, user, body):
    rows = selected(db, user, body.items)
    condition = body.condition
    values = {'counterparty': [r.counterparty for r in rows], 'description': [r.note for r in rows], 'account': [r.account for r in rows]}
    value = body.value or values[condition][0]
    value = value if condition == 'account' else normalize(value)
    if not value or any(not matches(condition, value, row) for row in rows):
        raise HTTPException(422, 'Условие должно подходить ко всем выбранным строкам')
    if not target(db, user, body.category_code): raise HTTPException(422, 'Статья недоступна')
    key = PREFIX + condition + ':' + value
    if len(key) > 300: raise HTTPException(422, 'Условие слишком длинное')
    affected = [r for r in db.scalars(cash.visible_query(db, user).where(Entry.direction == 'out')) if matches(condition, value, r)]
    basis = {'key': key, 'category': body.category_code, 'rows': sorted((r.id, r.version, str(r.amount)) for r in affected),
        'rules': sorted((r.id, r.version) for r in db.scalars(select(CashRule).where(CashRule.tenant_id == user['tenant_id'])))}
    return {'condition': condition, 'value': value, 'count': len(affected),
        'additional_count': len([r for r in affected if r.id not in {r.id for r in rows}]),
        'amount': format(sum((r.amount for r in affected), Decimal(0)), '.2f'), 'preview_hash': digest(basis)}


def rule_create(db, user, body):
    cash.ledger_lock(db, user['tenant_id'])
    preview = rule_preview(db, user, body)
    if body.preview_hash != preview['preview_hash']: raise HTTPException(409, 'Состав расходов изменился — повторите предпросмотр')
    key = PREFIX + body.condition + ':' + preview['value']
    previous = db.scalar(select(CashRule).where(CashRule.tenant_id == user['tenant_id'], CashRule.match_text == key))
    if previous: raise HTTPException(409, 'Правило уже существует')
    category = target(db, user, body.category_code)
    rule = CashRule(tenant_id=user['tenant_id'], match_text=key, category_code=category['code'], kind=category['kind'])
    db.add(rule); db.flush()
    log(db, user, 'cash.rule_created', {'rule_id': rule.id, 'selected_ids': [r.id for r in body.items], 'affected_count': preview['count']})
    return {'id': rule.id, 'version': rule.version, **preview}


def summary(db, user, period):
    start, _ = pnl.month_dates(period)
    from datetime import timedelta
    previous = (start - timedelta(days=1)).strftime('%Y-%m')
    def totals(month):
        result = Counter()
        for row in db.scalars(period_query(db, user, month)) if month >= '2000-01' else []:
            result[row.category_code or 'unclassified'] += row.amount
        return result
    current, before = totals(period), totals(previous)
    codes = sorted(current, key=lambda code: (-current[code], code))
    categories = {code: cash_categories.spec(db, user['tenant_id'], code) or {} for code in codes[:8]}
    items = [{'category_code': code, 'label': categories.get(code, {}).get('name', 'Без статьи' if code == 'unclassified' else 'Неизвестная статья'),
        'amount': format(current[code], '.2f'), 'previous_amount': format(before[code], '.2f')} for code in codes[:8]]
    if len(codes) > 8:
        items.append({'category_code': '', 'label': 'Остальные',
            'amount': format(sum((current[c] for c in codes[8:]), Decimal(0)), '.2f'),
            'previous_amount': format(sum((before[c] for c in codes[8:]), Decimal(0)), '.2f')})
    unresolved = db.scalar(period_query(db, user, period).where(needs_review()).with_only_columns(func.count(Entry.id)))
    return {'items': items, 'amount': format(sum(current.values(), Decimal(0)), '.2f'),
        'previous_amount': format(sum(before.values(), Decimal(0)), '.2f'), 'previous_period': previous,
        'has_data': bool(current), 'has_previous_data': bool(before), 'unresolved': unresolved}
