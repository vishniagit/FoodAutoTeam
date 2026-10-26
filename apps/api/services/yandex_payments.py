"""Market bank orders against explicit, existing cash-journal receipts."""
from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..opex_models import OpexEntry as Entry
from .marketplace_work import digest
from .yandex_market import day, money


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
        if (item and entry.links.get('ym_source_hash') == proof(item) and not item['conflict']
                and entry.amount == item['amount'] and abs((entry.day-day(item['key'][2])).days) <= 5
                and ('яндекс' in entry.counterparty.lower() or 'yandex' in entry.counterparty.lower())):
            item['received'] += entry.amount; item['receipt_ids'].append(entry.id)
    return result


def proof(item):
    return digest([*item['key'], format(item['amount'], '.2f')])


def proposals(db, user, receipts):
    result = []
    for item in orders(db, user['tenant_id']).values():
        if item['conflict'] or item['received'] or item['amount'] <= 0: continue
        fact = item['fact']; expected_day = day(item['key'][2])
        for entry in receipts:
            text = entry.counterparty.lower()
            if entry.links.get('payout_id') or not ('яндекс' in text or 'yandex' in text): continue
            if entry.amount != item['amount'] or abs((entry.day-expected_day).days) > 5: continue
            result.append({'receipt': {'id': entry.id, 'version': entry.version, 'day': str(entry.day), 'amount': str(entry.amount), 'account': entry.account, 'channel': 'Яндекс Маркет'},
                'expected': {'id': fact.id, 'version': fact.revision, 'day': str(expected_day), 'amount': str(item['amount']), 'channel': 'Яндекс Маркет', 'source': 'ym'}})
    return result


def confirm(db, user, body):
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
    if entry.links.get('payout_id'):
        if entry.links['payout_id'] == fact.id and entry.links.get('payout_request') == str(body.request_key) and entry.links.get('ym_source_hash') == proof(item):
            return {'id': entry.id, 'unchanged': True}
        raise HTTPException(409, 'Поступление уже связано с выплатой')
    if entry.version != body.operation_version or fact.revision != body.expected_version or item['received']:
        raise HTTPException(409, 'Данные сверки изменились — обновите')
    if entry.kind != 'marketplace_income' or entry.direction != 'in' or entry.planned or entry.review:
        raise HTTPException(422, 'Выберите подтверждённое банковское поступление площадки')
    if entry.amount != item['amount'] or abs((entry.day-day(item['key'][2])).days) > 5:
        raise HTTPException(422, 'Сумма или дата не соответствует поручению')
    if not ('яндекс' in entry.counterparty.lower() or 'yandex' in entry.counterparty.lower()):
        raise HTTPException(422, 'Поступление не относится к Яндекс Маркету')
    save_revision(db, user, entry); claim(db, entry, body.operation_version)
    entry.links = {**entry.links, 'payout_id': fact.id, 'payout_request': str(body.request_key), 'ym_source_hash': proof(item)}
    save_revision(db, user, entry)
    log(db, user, 'cash.yandex_payout_matched', {'id': entry.id, 'fact_id': fact.id, 'source_hash': proof(item)})
    return {'id': entry.id, 'unchanged': False}
