"""Market bank orders against explicit, existing cash-journal receipts."""
from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..opex_models import OpexEntry as Entry
from .marketplace_work import digest
from .yandex_market import day, money


LABELS = {
    'transactionType': {
        'Amount accrued': 'Начисление', 'Refund': 'Возврат', 'Amount withheld': 'Удержание',
        'Adjustment of retention': 'Корректировка удержания', 'Debit': 'Списание',
        'Deduction refund': 'Возврат удержания', 'PAYMENT': 'Платёж',
    },
    'transactionSource': {
        'Payment for Market services': 'Оплата услуг Маркета',
        'Points for the discount of the Market': 'Баллы за скидку Маркета',
        'Buyer payment': 'Платёж покупателя',
        'Yandex Plus discount points': 'Баллы за скидку Яндекс Плюса',
        'Refund of points for the Market discount': 'Возврат баллов за скидку Маркета',
        'Refund of buyer payment': 'Возврат платежа покупателя',
        'Discount for participation in joint promotions': 'Скидка за участие в совместных акциях',
        'Refund of the discount for participation in joint promotions': 'Возврат скидки за участие в совместных акциях',
        'Refund of points for the Yandex Plus discount': 'Возврат баллов за скидку Яндекс Плюса',
    },
    'paymentStatus': {
        'Will be withheld from buyer payments': 'Будет удержано из платежей покупателей',
        'For reference: the balance has been replenished': 'Справочно: баланс пополнен',
        'For reference: the balance will not be replenished': 'Справочно: баланс не будет пополнен',
        'For reference: the balance will be replenished': 'Справочно: баланс будет пополнен',
        'For reference: debited from the balance': 'Справочно: списано с баланса',
        'Will be transferred in accordance with payout schedule': 'Будет перечислено по графику выплат',
        'Transferred in accordance with payout schedule': 'Перечислено по графику выплат',
        'Will not be transferred because order was canceled': 'Не будет перечислено из-за отмены заказа',
        'Withheld from buyer payments': 'Удержано из платежей покупателей',
        'Will not be withheld due to order cancellation': 'Не будет удержано из-за отмены заказа',
        "Won't be withheld": 'Не будет удержано',
        'reported': 'Передано в отчёте',
    },
}
LABEL_INDEX = {field: {label.casefold(): ru for en, ru in names.items() for label in (en, ru)}
               for field, names in LABELS.items()}
LABEL_INDEX['transactionType'].update({'сумма начислена': 'Начисление', 'сумма удержана': 'Удержание',
                                      'начислено': 'Начисление', 'удержано': 'Удержание'})


def label(field, value):
    value = str(value or '').strip()
    return LABEL_INDEX[field].get(value.casefold(), value) or None


def recent_operations(db, tenant):
    facts = db.scalars(select(Fact).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id))
        .where(Fact.tenant_id == tenant, Account.provider == 'ym', Fact.kind == 'payments')
        .order_by(Fact.day.desc(), Fact.raw['transactionDate'].as_string().desc(), Fact.id.desc()).limit(50))
    return [dict(id=fact.id, day=fact.day, sku=fact.external_sku, amount=fact.amount,
                 type=label('transactionType', fact.raw.get('transactionType')),
                 source=label('transactionSource', fact.raw.get('transactionSource')),
                 status=label('paymentStatus', fact.raw.get('paymentStatus'))) for fact in facts]


def orders(db, tenant):
    result = {}
    accounts = list(db.scalars(select(Account.id).where(Account.tenant_id == tenant, Account.provider == 'ym')))
    for fact in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id.in_(accounts), Fact.kind == 'payments').order_by(Fact.id)):
        raw = fact.raw
        if not raw.get('bankOrderId') or not raw.get('bankOrderDate') or raw.get('bankSum') is None: continue
        key = (fact.account_id, str(raw['bankOrderId']), str(day(raw['bankOrderDate'])))
        amount = money(raw['bankSum'])
        item = result.setdefault(key, {'fact': fact, 'key': key, 'amount': amount, 'conflict': False, 'ids': [], 'received': Decimal(0), 'receipt_ids': []})
        item['conflict'] |= item['amount'] != amount
        item['ids'].append(fact.id)
    by_id = {identity: item for item in result.values() for identity in item['ids']}
    entries = db.scalars(select(Entry).where(Entry.tenant_id == tenant, Entry.deleted_at.is_(None), Entry.kind == 'marketplace_income',
        Entry.direction == 'in', Entry.review.is_(False), Entry.planned.is_(False)))
    for entry in entries:
        item = by_id.get(entry.links.get('payout_id'))
        statement_confirmed = entry.source.get('bank_provider') == 'ym' and entry.links.get('bank_payout_confirmed')
        legacy_confirmed = (item and entry.amount == item['amount']
                            and abs((entry.day-day(item['key'][2])).days) <= 5 and market_payer(entry))
        if item and entry.links.get('ym_source_hash') == proof(item) and not item['conflict'] and (statement_confirmed or legacy_confirmed):
            item['received'] += entry.amount; item['receipt_ids'].append(entry.id)
    return result


def proof(item):
    return digest([*item['key'], format(item['amount'], '.2f')])


def market_payer(entry):
    text = entry.counterparty.lower()
    return entry.source.get('bank_provider') == 'ym' or 'яндекс' in text or 'yandex' in text


def proposals(db, user, receipts, *, known_orders=None):
    result = []
    if known_orders is None:
        known_orders = orders(db, user['tenant_id'])
    for item in known_orders.values():
        if item['conflict'] or item['received'] or item['amount'] <= 0: continue
        fact = item['fact']; expected_day = day(item['key'][2])
        for entry in receipts:
            if entry.links.get('payout_id') or entry.links.get('receipt_id') or not market_payer(entry): continue
            if entry.links.get('marketplace_account_id', fact.account_id) != fact.account_id: continue
            if entry.amount != item['amount'] or abs((entry.day-expected_day).days) > 5: continue
            result.append({'receipt': {'id': entry.id, 'version': entry.version, 'day': str(entry.day), 'amount': str(entry.amount), 'account': entry.account, 'channel': 'Яндекс Маркет'},
                'expected': {'id': fact.id, 'version': fact.revision, 'day': str(expected_day), 'amount': str(item['amount']), 'channel': 'Яндекс Маркет', 'source': 'ym'}})
    return result


def confirm(db, user, body, *, automatic=False):
    from . import cash_ledger
    from .cash_audit import save_revision
    from .operations import claim
    from .audit import log
    from .yandex_market import day
    # Lock the business before checking duplicate matches across transactions
    # belonging to the same bank order, including concurrent confirmations.
    fact = db.scalar(select(Fact).where(Fact.tenant_id == user['tenant_id'], Fact.id == body.expected_id, Fact.kind == 'payments'))
    if not fact: raise HTTPException(404, 'Поручение Маркета не найдено')
    account = db.scalar(select(Account).where(Account.tenant_id == user['tenant_id'], Account.id == fact.account_id, Account.provider == 'ym').with_for_update())
    if not account: raise HTTPException(404, 'Кабинет Маркета не найден')
    db.refresh(fact)
    entry = cash_ledger.owned(db, user, body.operation_id)
    item = next((o for o in orders(db, user['tenant_id']).values() if fact.id in o['ids']), None)
    if not item or item['conflict']: raise HTTPException(409, 'Данные поручения неполные или противоречивые')
    if entry.links.get('receipt_id'):
        raise HTTPException(409, 'Поступление уже связано с выплатой')
    if entry.links.get('payout_id'):
        if entry.links['payout_id'] == fact.id and entry.links.get('payout_request') == str(body.request_key) and entry.links.get('ym_source_hash') == proof(item):
            return {'id': entry.id, 'unchanged': True}
        raise HTTPException(409, 'Поступление уже связано с выплатой')
    if entry.version != body.operation_version or fact.revision != body.expected_version or item['received']:
        raise HTTPException(409, 'Данные сверки изменились — обновите')
    if entry.kind != 'marketplace_income' or entry.direction != 'in' or entry.planned or entry.review:
        raise HTTPException(422, 'Выберите подтверждённое банковское поступление площадки')
    if entry.links.get('marketplace_account_id', fact.account_id) != fact.account_id:
        raise HTTPException(422, 'Поступление относится к другому кабинету')
    bank_statement = entry.source.get('bank_provider') == 'ym'
    if bank_statement:
        from . import calc_settings
        window = calc_settings.get(db, user['tenant_id'], 'channels.payout_days')
    else:
        window = 5
    if (entry.amount != item['amount'] and (automatic or not bank_statement)) or abs((entry.day-day(item['key'][2])).days) > window:
        raise HTTPException(422, 'Сумма или дата не соответствует поручению')
    if not market_payer(entry):
        raise HTTPException(422, 'Поступление не относится к Яндекс Маркету')
    from .bank_statements import AUTOMATIC
    save_revision(db, user, entry); claim(db, entry, body.operation_version)
    entry.links = {**entry.links, 'payout_id': fact.id, 'payout_request': str(body.request_key), 'ym_source_hash': proof(item)}
    if bank_statement:
        entry.links = {**entry.links, 'bank_payout_confirmed': True}
    if automatic:
        entry.links = {**entry.links, 'bank_payout_method': AUTOMATIC}
    save_revision(db, user, entry)
    log(db, user, 'cash.yandex_payout_matched', {'id': entry.id, 'fact_id': fact.id, 'source_hash': proof(item),
        **({'method': AUTOMATIC} if automatic else {})})
    return {'id': entry.id, 'unchanged': False}
