"""Conservative proposals and exact allocations for imported bank receipts."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from ..pnl_models import PnlMonth
from . import calc_settings, payout_reconciliation as reconciliation, payout_register_v2 as register
from .audit import log
from .cash_audit import save_revision
from .operations import claim
from .pnl_period_lock import assert_entry_open

OPEN = {'waiting', 'unreconciled', 'partial'}
AUTOMATIC = register.AUTOMATIC


def remaining(row):
    return Decimal(row['amount']) - Decimal(row['received'] or 0)


def fits(entry, row, window):
    if row['state'] not in OPEN or not row['amount'] or remaining(row) <= 0:
        return False
    if row['provider'] != entry.source.get('bank_provider'):
        return False
    if entry.links.get('marketplace_account_id') not in (None, row.get('account_id')):
        return False
    if row['cash_account'] not in (None, entry.account):
        return False
    offset = (entry.day - date.fromisoformat(row['until'])).days
    return abs(offset) <= window if row['provider'] == 'ym' else 0 <= offset <= window


def wb_groups(candidates, amount):
    by_cabinet = defaultdict(list)
    for row in candidates:
        if row['complete'] and row['provider'] == 'wb' and row['state'] != 'partial':
            by_cabinet[row['account_id']].append(row)
    for rows in by_cabinet.values():
        rows.sort(key=lambda row: row['since'])
        for index, first in enumerate(rows):
            total = remaining(first)
            previous = first
            for end in range(index + 1, len(rows)):
                second = rows[end]
                if date.fromisoformat(second['since']) != date.fromisoformat(previous['until']) + timedelta(days=1):
                    break
                total += remaining(second)
                if total > amount:
                    break
                if total == amount:
                    yield tuple(rows[index:end + 1])
                    break
                previous = second


def options_for(entry, rows, window):
    candidates = [row for row in rows if fits(entry, row, window)]
    exact = [row for row in candidates if row['complete'] and remaining(row) == entry.amount]
    if exact:
        nearest = min(abs((entry.day - date.fromisoformat(row['expected_on'])).days) for row in exact)
        exact = [row for row in exact if abs((entry.day - date.fromisoformat(row['expected_on'])).days) == nearest]
    options = [(row,) for row in exact]
    if entry.source.get('bank_provider') == 'wb':
        options.extend(wb_groups(candidates, entry.amount))
    return candidates, options


def proposals(db, user, rows, entries):
    window = calc_settings.get(db, user['tenant_id'], 'channels.payout_days')
    by_provider = defaultdict(list)
    for row in rows:
        by_provider[row['provider']].append(row)
    result = []
    claims = Counter()
    for entry in entries:
        provider = entry.source.get('bank_provider')
        if not provider or entry.links.get('receipt_id') or entry.links.get('payout_id'):
            continue
        candidates, options = options_for(entry, by_provider[provider], window)
        for key in {row['key'] for option in options for row in option}:
            claims[key] += 1
        result.append((entry, candidates, options))
    return [(entry, candidates, options, options[0] if len(options) == 1 and
             all(claims[row['key']] == 1 for row in options[0]) else ())
            for entry, candidates, options in result]


def reading(db, user, rows, entries, account_names):
    for entry, candidates, options, _ in proposals(db, user, rows, entries):
        groups = [option for option in options if len(option) > 1]
        if options:
            candidates = [option[0] for option in options if len(option) == 1]
        for row in candidates:
            suggestion = {'id': entry.id, 'version': entry.version, 'amount': f'{entry.amount:.2f}',
                          'received_on': str(entry.day), 'account': entry.account,
                          'account_name': account_names.get(entry.account, entry.account), 'counterparty': entry.counterparty,
                          'difference': f'{entry.amount - remaining(row):.2f}', 'bank_review': True}
            if row['provider'] == 'ym':
                suggestion['expected_version'] = row['expected_version']
            row['suggestions'].append(suggestion)
            row['suggestions'].sort(key=lambda item: (abs(Decimal(item['difference'])), item['received_on'], item['id']))
        for group in groups:
            first = group[0]
            first['suggestions'].append({
                'id': entry.id, 'version': entry.version, 'amount': f'{entry.amount:.2f}', 'received_on': str(entry.day),
                'account': entry.account, 'account_name': account_names.get(entry.account, entry.account),
                'counterparty': entry.counterparty, 'difference': '0.00', 'bank_review': True,
                'periods': [row['reconcile_ref'] for row in group], 'group_until': group[-1]['until'],
            })


def request_key(entry, reference):
    return str(uuid5(NAMESPACE_URL, f'{entry.tenant_id}/bank-statement/{entry.id}/{reference}'))


def allocate_group(db, user, entry, rows, key, *, automatic):
    assert_entry_open(db, user['tenant_id'], entry)
    window = calc_settings.get(db, user['tenant_id'], 'channels.payout_days')
    group = 'bank-statement:' + entry.id
    source_reference = 'cash-ledger:' + entry.id
    note = AUTOMATIC if automatic else 'Подтверждено по выписке'
    receipt, _ = reconciliation.create(db, user, 'receipt', {
        'amount': f'{entry.amount:.2f}', 'currency': 'RUB', 'reference': group, 'source_ref': source_reference,
        'source_transaction_id': source_reference, 'source_note': note, 'idempotency_key': request_key(entry, group),
        'channel': 'WB', 'account': register.ACCOUNT, 'bank_account_label': entry.account, 'received_on': str(entry.day),
    })
    for row in rows:
        expected = register.expected_fact(db, user, row['reconcile_ref'], row)
        allocation = expected.amount_minor - expected.allocated_minor
        if allocation != int(remaining(row) * 100):
            raise HTTPException(409, 'Сумма выплаты изменилась. Проверьте сопоставление')
        pair = {'expected_id': expected.id, 'expected_version': expected.reconciliation_version,
                'receipt_id': receipt.id, 'receipt_version': receipt.reconciliation_version,
                'date_window_days': window, 'tolerance': '0.00'}
        preview = reconciliation.preview(db, user, pair, statement_group=True)
        reconciliation.record(db, user, {**pair, 'preview_hash': preview['preview_hash'],
            'action': 'allocate', 'allocation': reconciliation.money(allocation), 'accept_shortfall': False,
            'source_note': note, 'idempotency_key': request_key(entry, row['key'])}, statement_group=True)
    save_revision(db, user, entry)
    claim(db, entry, entry.version)
    entry.links = {**entry.links, 'receipt_id': receipt.id, 'payout_periods': [row['key'] for row in rows],
                   'payout_request': key}
    save_revision(db, user, entry)
    log(db, user, 'cash.payout_matched', {'id': entry.id, 'receipt_id': receipt.id,
                                          'periods': entry.links['payout_periods'], 'method': note})


def confirm_group(db, user, entry, since, body):
    from . import platform_payouts
    keys = [register.key('wb', reference) for reference in body.periods]
    if entry.links.get('payout_request') == body.request_key and entry.links.get('payout_periods') == keys:
        return {'id': entry.id, 'unchanged': True}
    if entry.links.get('receipt_id') or entry.links.get('payout_id') or entry.version != body.operation_version:
        raise HTTPException(409, 'Поступление изменилось. Обновите предложения')
    if since != body.periods[0] or entry.source.get('bank_provider') != 'wb' or entry.kind != 'marketplace_income' or entry.review or entry.planned:
        raise HTTPException(422, 'Выберите поступление WB и первый период группы')
    rows = platform_payouts._listing(db, user, bank_reviews=False)['items']
    window = calc_settings.get(db, user['tenant_id'], 'channels.payout_days')
    candidates = [row for row in rows if fits(entry, row, window)]
    group = next((option for option in wb_groups(candidates, entry.amount) if [row['key'] for row in option] == keys), None)
    if group is None:
        raise HTTPException(409, 'Суммы или периоды изменились. Обновите предложения')
    allocate_group(db, user, entry, group, body.request_key, automatic=False)
    return {'id': entry.id, 'state': 'matched', 'unchanged': False}


def reconcile(db, user, evidence):
    from ..opex_models import OpexEntry
    from . import cash_ledger, platform_payouts
    if not any(entry.kind == 'marketplace_income' and entry.source.get('bank_provider') for entry in evidence):
        return 0
    known = {entry.id for entry in evidence}
    rows = platform_payouts._listing(db, user, bank_reviews=False)['items']
    entries = list(db.scalars(cash_ledger.visible_query(db, user).where(
        OpexEntry.kind == 'marketplace_income', OpexEntry.direction == 'in', OpexEntry.planned.is_(False),
        OpexEntry.review.is_(False), OpexEntry.source['bank_provider'].as_string().is_not(None))))
    closed = set(db.scalars(select(PnlMonth.month).where(PnlMonth.tenant_id == user['tenant_id'], PnlMonth.status == 'closed')))
    count = 0
    for entry, _, _, option in proposals(db, user, rows, entries):
        if entry.id not in known or not option or entry.day.replace(day=1) in closed or entry.period in closed:
            continue
        try:
            with db.begin_nested():
                if len(option) > 1:
                    allocate_group(db, user, entry, option, request_key(entry, option[0]['key']), automatic=True)
                else:
                    row = option[0]
                    register.match(db, user, row['provider'], row['reconcile_ref'],
                        register.Match(operation_id=entry.id, operation_version=entry.version,
                                       expected_version=row.get('expected_version'), request_key=request_key(entry, row['key'])),
                        automatic=True)
        except HTTPException as error:
            if error.status_code not in (409, 422):
                raise
            continue
        count += len(option)
    return count
