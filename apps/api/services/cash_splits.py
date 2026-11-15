"""Accounting allocations of one bank movement; bank amounts and import anchors stay intact."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from fastapi import HTTPException
from .audit import log
from .cash_import import KINDS, digest
from .opex import money

EXPENSE_KINDS = {'opex', 'salary', 'tax', 'financial_expense', 'cogs_payment'}


def parts(row):
    source = row.source or {}
    return source.get('split', {}).get('parts', []) if source.get('split_key') else []


def prepare(db, user, row, body):
    from . import cash_ledger
    from .expense_requests import assert_cash_editable
    if row.planned: raise HTTPException(422, 'Разделение доступно для фактического банковского платежа')
    from .pnl_period_lock import assert_entry_open
    assert_entry_open(db, user['tenant_id'], row)
    assert_cash_editable(db, user['tenant_id'], row.id)
    if row.kind == 'other_income':
        from .b2b_orders import allocated
        if allocated(db, user, 'cash_entry_id', row.id): raise HTTPException(409, 'Сначала отмените привязку поступления к оптовому заказу')
    normalized = []
    for part in body.parts:
        if part.kind not in KINDS or part.kind == 'unclassified': raise HTTPException(422, 'Выберите подтверждённое назначение каждой части')
        direction = 'out' if part.kind in EXPENSE_KINDS else 'in' if part.kind in {'marketplace_income', 'other_income'} else row.direction
        if row.direction=='in' and row.kind in EXPENSE_KINDS and part.kind in EXPENSE_KINDS:
            direction='in'
        values = cash_ledger.validate(db, user, {'amount': part.amount, 'kind': part.kind, 'category_code': part.category_code,
            'period': part.period, 'vat': part.vat, 'note': part.note, 'direction': direction,
            'day': row.day, 'account': row.account, 'planned': False, 'counterparty': row.counterparty, 'links': {}})
        normalized.append({key: money(value) if isinstance(value, Decimal) else str(value) if key == 'period' else value
            for key, value in values.items() if key in {'amount', 'kind', 'category_code', 'category', 'period', 'vat', 'note', 'direction', 'review'}})
    total = sum((Decimal(p['amount']) for p in normalized), Decimal(0))
    if row.vat is not None and (any(p['vat'] is None for p in normalized) or sum((Decimal(p['vat']) for p in normalized), Decimal(0)) != row.vat):
        raise HTTPException(422, 'Распределите весь НДС исходной операции по частям')
    return normalized, total


def preview(db, user, row, body):
    if row.version != body.version: raise HTTPException(409, 'Операция изменилась; обновите её перед разделением')
    normalized, total = prepare(db, user, row, body)
    return {'original_amount': money(row.amount), 'total': money(total), 'difference': money(row.amount-total),
        'valid': total == row.amount, 'parts': normalized, 'version': row.version}


def save(db, user, row, body):
    from .cash_audit import save_revision
    from .operations import claim
    fingerprint = digest(body.model_dump(mode='json', exclude={'version', 'request_key'}))
    if (row.source or {}).get('split_key') == str(body.request_key):
        if row.source.get('split_hash') != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого разделения')
        return row
    if row.version != body.version: raise HTTPException(409, 'Операция изменилась; введённые части сохранены в форме')
    normalized, total = prepare(db, user, row, body)
    if total != row.amount: raise HTTPException(422, 'Сумма частей должна равняться исходной сумме до копейки')
    save_revision(db, user, row); claim(db, row, body.version)
    for part in normalized: part['id'] = str(uuid4())
    row.source = {**deepcopy(row.source or {}), 'split_key': str(body.request_key), 'split_hash': fingerprint,
        'split_payroll': bool((row.source or {}).get('split_payroll')) or any(p['kind'] == 'salary' for p in normalized),
        'split': {'parts': normalized, 'reason': body.reason}}
    row.review = False
    save_revision(db, user, row)
    log(db, user, 'cash.split', {'id': row.id, 'version': row.version, 'parts': len(normalized)})
    return row


def accrual_parts(row):
    """Virtual accrual rows; never additional bank payments or statement matches."""
    for part in parts(row):
        values = {column.name: getattr(row, column.name) for column in row.__table__.columns}
        values.update(part)
        values.update(id=row.id+':'+part['id'], amount=Decimal(part['amount']), period=date.fromisoformat(part['period']),
                      vat=Decimal(part['vat']) if part['vat'] is not None else None, source=deepcopy(row.source), parent_id=row.id)
        yield SimpleNamespace(**values)
