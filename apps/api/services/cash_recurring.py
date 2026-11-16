"""Recurring cash plans shared by v2 and v3; settled payments remain immutable."""
from calendar import monthrange
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import select
from ..models import now
from ..opex_models import CashRecurring, OpexEntry
from . import cash_ledger as cash
from .cash_import import digest
from .cash_audit import save_revision
from .operations import claim
from .audit import log
from .pnl_period_lock import assert_entry_open, assert_month_open


def present(row):
    return {'id': row.id, 'version': row.version, 'amount': format(row.amount, '.2f'),
            **{k: getattr(row, k) for k in ('account', 'category_code', 'kind', 'day_of_month',
                'starts_on', 'ends_on', 'note', 'active', 'counterparty')}}


def visible(db, user):
    query = select(CashRecurring).where(CashRecurring.tenant_id == user['tenant_id'])
    if not cash.can_payroll(db, user):
        # A template that has ever generated private payments remains private.
        from ..cash_audit_models import CashEntryRevision as Revision
        private = select(Revision.id).where(Revision.tenant_id == user['tenant_id'],
            Revision.snapshot['source']['recurring_id'].as_string() == CashRecurring.id,
            Revision.snapshot['kind'].as_string() == 'salary').exists()
        query = query.where(CashRecurring.kind != 'salary', CashRecurring.category_code != 'salary', ~private)
    return query


def owned(db, user, identity):
    row = db.scalar(visible(db, user).where(CashRecurring.id == identity).with_for_update())
    if row is None: raise HTTPException(404, 'Регулярный платёж не найден')
    return row


def generate(db, user, row, effective_on):
    template = cash.validate(db, user, {'account': row.account, 'category_code': row.category_code,
        'kind': row.kind, 'direction': 'out', 'period': effective_on, 'links': {}})
    month = row.starts_on.replace(day=1)
    changed = 0
    while month <= row.ends_on:
        day = month.replace(day=min(row.day_of_month, monthrange(month.year, month.month)[1]))
        if max(row.starts_on, effective_on) <= day <= row.ends_on:
            key = digest({'recurring': row.id, 'day': str(day)})
            entry = db.scalar(select(OpexEntry).where(OpexEntry.tenant_id == user['tenant_id'],
                OpexEntry.source_key == key).with_for_update())
            if entry is None or entry.planned and not entry.links.get('settled_by') and not (entry.source or {}).get('manual_override'):
                assert_month_open(db, user['tenant_id'], month)
                if entry is None:
                    entry = OpexEntry(tenant_id=user['tenant_id'], day=day, period=month,
                        account=row.account, direction='out', category=template['category'], category_code=row.category_code,
                        kind=row.kind, amount=row.amount, note=row.note, counterparty=row.counterparty,
                        planned=True, created_by=user['id'], source_key=key, source={'recurring_id': row.id})
                    db.add(entry)
                else:
                    assert_entry_open(db, user['tenant_id'], entry)
                    from .expense_requests import assert_cash_editable
                    assert_cash_editable(db, user['tenant_id'], entry.id)
                    save_revision(db, user, entry); claim(db, entry, entry.version)
                    entry.amount = row.amount; entry.deleted_at = None
                db.flush(); save_revision(db, user, entry); changed += 1
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return changed


def create(db, user, body):
    cash.ledger_lock(db, user['tenant_id'])
    values = body.model_dump(exclude={'id', 'expense_id'})
    values.setdefault('counterparty', '')
    if values['category_code'] == 'salary': values['kind'] = 'salary'
    previous = db.get(CashRecurring, str(body.id))
    if previous:
        if previous.tenant_id != user['tenant_id']: raise HTTPException(404)
        if previous.kind == 'salary': cash.payroll_required(db, user)
        if any(getattr(previous, key) != value for key, value in values.items()):
            raise HTTPException(409, 'Ключ повторения уже использован')
        return {**present(previous), 'created': 0, 'unchanged': True}
    if getattr(body, 'expense_id', None):
        expense = cash.owned(db, user, body.expense_id)
        if expense.direction != 'out': raise HTTPException(422, 'Выберите расход')
    cash.seed(db, user['tenant_id'])
    template = cash.validate(db, user, {'account': body.account, 'category_code': body.category_code,
        'kind': body.kind, 'direction': 'out', 'period': body.starts_on, 'links': {}})
    values['kind'] = template['kind']
    row = CashRecurring(id=str(body.id), tenant_id=user['tenant_id'], **values)
    db.add(row); db.flush()
    created = generate(db, user, row, row.starts_on)
    log(db, user, 'cash.recurring_created', {'id': row.id, 'planned': created})
    return {**present(row), 'created': created, 'unchanged': False}


def update(db, user, identity, body):
    cash.ledger_lock(db, user['tenant_id'])
    row = owned(db, user, identity)
    assert_month_open(db, user['tenant_id'], body.effective_on)
    if body.effective_on < row.starts_on or body.effective_on > row.ends_on:
        raise HTTPException(422, 'Дата изменения вне срока повторения')
    claim(db, row, body.version)
    if body.amount is not None: row.amount = body.amount
    if body.active is not None: row.active = body.active
    changed = 0
    if row.active:
        changed = generate(db, user, row, body.effective_on)
    else:
        entries = db.scalars(select(OpexEntry).where(OpexEntry.tenant_id == user['tenant_id'],
            OpexEntry.source['recurring_id'].as_string() == row.id, OpexEntry.deleted_at.is_(None),
            OpexEntry.planned.is_(True), OpexEntry.day >= body.effective_on).with_for_update())
        for entry in entries:
            if entry.links.get('settled_by') or entry.source.get('manual_override'): continue
            assert_entry_open(db, user['tenant_id'], entry)
            from .expense_requests import assert_cash_editable
            assert_cash_editable(db, user['tenant_id'], entry.id)
            save_revision(db, user, entry); claim(db, entry, entry.version)
            entry.deleted_at = now(); save_revision(db, user, entry); changed += 1
    db.flush()
    log(db, user, 'cash.recurring_updated', {'id': row.id, 'version': row.version,
        'effective_on': str(body.effective_on), 'active': row.active, 'planned': changed})
    return {**present(row), 'changed': changed}
