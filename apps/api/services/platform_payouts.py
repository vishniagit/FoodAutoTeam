"""Shared payout register and forecast inputs for the platform."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import json
from statistics import median_low

from sqlalchemy import select

from ..opex_models import CashAccount, OpexEntry
from . import bank_payouts, calc_settings, cash_ledger, payout_register_v2, payouts_v2, yandex_payments
from .platform_finance_cache import finance_cached
from .pnl import money


UNRECONCILED = 'unreconciled'
UNRECONCILED_NAME = 'Не сверено: нет поступлений из банка'


def listing(db, user):
    return finance_cached(db, user, 'platform-payouts', lambda: _listing(db, user))


def _market_rows(db, user, bank_rows):
    tenant = user['tenant_id']
    orders = yandex_payments.orders(db, tenant)
    if not orders:
        return []
    account_labels = {account.id: account.label for account in payouts_v2.settlement_accounts(db, tenant)
                      if account.provider == 'ym'}
    bank_by_id = {entry.id: entry for entry in bank_rows}
    suggestions = defaultdict(list)
    for pair in yandex_payments.proposals(db, user, bank_rows, known_orders=orders):
        receipt, expected = pair['receipt'], pair['expected']
        suggestions[expected['id']].append({
            **receipt, 'received_on': receipt['day'], 'difference': '0.00',
            'expected_version': expected['version'],
        })
    rows = []
    for order in orders.values():
        account, number, order_day = order['key']
        amount, received, conflict = order['amount'], order['received'], order['conflict']
        if conflict:
            state, name = 'conflict', 'Противоречивые поручения'
        elif not received:
            state, name = 'waiting', payout_register_v2.STATE['waiting']
        elif received == amount:
            state, name = 'matched', payout_register_v2.STATE['matched']
        else:
            state, name = 'mismatch', payout_register_v2.STATE['mismatch']
        receipts = [bank_by_id[identity] for identity in order['receipt_ids'] if identity in bank_by_id]
        rows.append({
            'key': ':'.join(('ym', account, number, order_day)), 'provider': 'ym', 'channel': 'Яндекс Маркет',
            'account_id': account, 'account_label': account_labels.get(account), 'basis': 'bank_order',
            'bank_order': number, 'since': order_day, 'until': order_day,
            'amount': None if conflict else money(amount), 'report_amount': money(amount),
            'complete': not conflict, 'without': [], 'received': None if conflict else money(received),
            'difference': money(received - amount) if received and not conflict else None,
            'state': state, 'state_name': name, 'reconcile_ref': order['fact'].id,
            'expected_version': order['fact'].revision,
            'reason': 'Суммы строк одного поручения не совпадают' if conflict else None,
            'receipt_ids': order['receipt_ids'],
            'receipts': [{'on': str(entry.day), 'amount': money(entry.amount), 'bank_account': entry.account,
                          'document': entry.links.get('bank_payout_method', 'Запись журнала')} for entry in receipts],
            'suggestions': suggestions[order['fact'].id],
        })
    return rows


def _delays(db, tenant, rows):
    history = defaultdict(list)
    for row in rows:
        if row['state'] in ('matched', 'accepted') and row['receipts']:
            first = min(date.fromisoformat(receipt['on']) for receipt in row['receipts'])
            lag = (first - date.fromisoformat(row['until'])).days
            if lag >= 0:
                history[row['provider']].append(lag)
    result = {}
    for provider in calc_settings.PROVIDERS:
        configured = calc_settings.get(db, tenant, 'channels.payout_delay_days', provider)
        # Without bank history reuse the register's original next-day baseline.
        # For Market the report already supplies the date of the bank order.
        fallback = 0 if provider == 'ym' else 1
        result[provider] = configured if configured >= 0 else median_low(history[provider]) if history[provider] else fallback
    return result


def _listing(db, user, *, bank_reviews=True):
    result = payout_register_v2.listing(db, user) if bank_reviews else payout_register_v2._listing(db, user)
    tenant = user['tenant_id']
    today = date.fromisoformat(result['today'])
    grace = calc_settings.get(db, tenant, 'channels.payout_grace_days')
    mapping = json.loads(calc_settings.get(db, tenant, 'channels.payout_cash_accounts'))
    accounts = dict(db.execute(select(CashAccount.code, CashAccount.name).where(
        CashAccount.tenant_id == tenant, CashAccount.code != 'manual')).all())
    bank_data_missing = not db.scalar(select(CashAccount.id).where(
        CashAccount.tenant_id == tenant, CashAccount.bank_number.is_not(None),
        CashAccount.statement_through.is_not(None)).limit(1))
    bank_rows = list(db.scalars(cash_ledger.visible_query(db, user).where(
        OpexEntry.kind == 'marketplace_income', OpexEntry.direction == 'in',
        OpexEntry.planned.is_(False), OpexEntry.review.is_(False))))
    rows = [*result['items'], *_market_rows(db, user, bank_rows)]
    delays = _delays(db, tenant, rows)
    statement_ids = {entry.id for entry in bank_rows if entry.source.get('bank_provider')}
    for row in rows:
        planned_day = date.fromisoformat(row['until']) + timedelta(days=delays[row['provider']])
        row['expected_on'] = str(planned_day)
        row['open_amount'] = money(payout_register_v2.open_amount(row))
        account = mapping.get(row.get('account_id'))
        row['cash_account'] = account if account in accounts else None
        row['cash_account_name'] = accounts.get(account)
        if row['state'] == 'waiting' and today > planned_day + timedelta(days=grace):
            row.update(state=UNRECONCILED, state_name=UNRECONCILED_NAME if bank_data_missing else 'Не сверено: не найдено сопоставление')
        # Statement suggestions use the actual receiving account and payment
        # window. Legacy ledger suggestions retain their original rules.
        row['suggestions'] = [item for item in row['suggestions'] if item['id'] not in statement_ids]
    if bank_reviews:
        bank_payouts.reading(db, user, rows, bank_rows, accounts)
        for row in rows:
            for receipt in row['receipts']:
                receipt['bank_account'] = accounts.get(receipt['bank_account'], receipt['bank_account'])
    rows.sort(key=lambda row: (row['since'], row['key']), reverse=True)
    waiting = [row for row in rows if row['state'] == 'waiting']
    unreconciled = [row for row in rows if row['state'] == UNRECONCILED]
    return {**result, 'items': rows, 'summary': {
        'waiting': len(waiting), 'expected_open': money(sum(Decimal(row['open_amount']) for row in waiting)),
        'unreconciled': len(unreconciled),
        'unreconciled_amount': money(sum(Decimal(row['open_amount']) for row in unreconciled)),
        'unreconciled_since': min((row['expected_on'] for row in unreconciled), default=None),
        'mismatch': sum(row['state'] in ('mismatch', 'conflict') for row in rows),
    }, 'bank_data_missing': bank_data_missing,
        'reason': None if rows else 'Нет загруженных расчётных периодов и банковских поручений площадок',
        'market_operations': yandex_payments.recent_operations(db, tenant)}


def forecast_rows(db, user, until):
    register = listing(db, user)
    today = date.fromisoformat(register['today'])
    through = min(today, until) + timedelta(days=60)
    return today, [{
        'id': row['key'], 'day': row['expected_on'], 'amount': row['open_amount'],
        'account': row['cash_account'], 'account_name': row['cash_account_name'], 'channel': row['channel'],
    } for row in register['items'] if row['state'] == 'waiting'
        and today <= date.fromisoformat(row['expected_on']) <= through and Decimal(row['open_amount']) > 0]
