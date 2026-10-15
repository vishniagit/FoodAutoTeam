"""Payouts against bank receipts, period by period. The expected amount of each
closed settlement period comes from the marketplace reports (see payouts_v2);
a person enters what arrived in the bank and decides about any difference.
Records go through the payout reconciliation service with its unchangeable
history; nothing is read from or sent to the bank."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from ..models import Task
from ..payout_reconciliation_models import ExpectedPayout as Expected, BankReceipt as Receipt
from ..security import permissions
from . import payout_reconciliation as service
from . import payouts_v2
from .marketplace_reports import today as moscow_today
from .tasks_v2 import ACTIVE

CHANNELS = {'wb': 'WB', 'ozon': 'Ozon'}
ACCOUNT = 'основной кабинет'
WINDOW = 30
STATE = {'waiting': 'Ждём деньги', 'matched': 'Сошлось', 'accepted': 'Разница принята', 'mismatch': 'Расхождение', 'partial': 'Пришло частично'}


class Received(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    received_on: date
    bank_account: str = Field(min_length=1, max_length=100)
    document: str = Field(min_length=1, max_length=100)
    note: str = Field(default='', max_length=2000)
    decision: str = Field(pattern='^(accept|mismatch)$')
    idempotency_key: str = Field(min_length=36, max_length=36)


def key(provider, since):
    return f'{provider}:{since}'


def listing(db, user):
    if 'finance.read' not in permissions(user): raise HTTPException(403, 'Нет доступа к финансам')
    tenant = user['tenant_id']
    periods = [p for p in payouts_v2.overview(db, user)['items'] if p['closed']]
    expected = {e.source_transaction_id: e for e in db.scalars(select(Expected).where(Expected.tenant_id == tenant, Expected.account == ACCOUNT))}
    receipts = {}
    for r in db.scalars(select(Receipt).where(Receipt.tenant_id == tenant, Receipt.account == ACCOUNT).order_by(Receipt.received_on)):
        receipts.setdefault(r.reference, []).append(r)
    tasks = {t.object_ref for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.status.in_(ACTIVE), Task.source.like('payout%')))}
    items = []
    for p in periods:
        k = key(p['provider'], p['since'])
        e, got = expected.get(k), receipts.get(k, [])
        received = sum((Decimal(service.money(r.amount_minor)) for r in got), Decimal(0))
        amount = Decimal(p['amount'])
        state = 'waiting'
        if e:
            s = service.state(e)
            state = {'matched': 'matched', 'shortfall_within_tolerance': 'accepted', 'mismatch': 'mismatch'}.get(s, 'partial' if got else 'waiting')
        items.append({'key': k, 'provider': p['provider'], 'channel': CHANNELS[p['provider']], 'since': p['since'], 'until': p['until'],
                      'amount': str(amount if not e else Decimal(service.money(e.amount_minor))), 'report_amount': p['amount'], 'complete': p['complete'],
                      'without': p['without'], 'received': str(received), 'difference': str(received-(Decimal(service.money(e.amount_minor)) if e else amount)),
                      'state': state, 'state_name': STATE[state], 'task': bool(e and any(t.startswith('payout') for t in tasks)),
                      'receipts': [{'on': r.received_on.isoformat(), 'amount': service.money(r.amount_minor), 'bank_account': r.bank_account_label, 'document': r.source_ref} for r in got]})
    open_ = [i for i in items if i['state'] in ('waiting', 'partial', 'mismatch')]
    return {'items': items, 'summary': {'waiting': sum(i['state'] == 'waiting' for i in items), 'mismatch': sum(i['state'] == 'mismatch' for i in items),
            'expected_open': str(sum((Decimal(i['amount'])-Decimal(i['received']) for i in open_ if i['state'] != 'mismatch'), Decimal(0)))},
            'banks': sorted({r.bank_account_label for rs in receipts.values() for r in rs}), 'today': moscow_today().isoformat(),
            'can': {'write': 'finance.write' in permissions(user)}}


def receive(db, user, provider, since, body):
    """Registers the expected payout (once per period) and the receipt, then
    allocates it; a difference is accepted or recorded as a mismatch with a task."""
    if 'finance.write' not in permissions(user): raise HTTPException(403, 'Сверку записывает финансист')
    if provider not in CHANNELS: raise HTTPException(404, 'Площадка не найдена')
    period = next((p for p in payouts_v2.overview(db, user)['items'] if p['provider'] == provider and p['since'] == since and p['closed']), None)
    if not period: raise HTTPException(404, 'Закрытый период выплаты не найден')
    k, channel, until = key(provider, since), CHANNELS[provider], date.fromisoformat(period['until'])
    if body.received_on > moscow_today(): raise HTTPException(422, 'Дата поступления в будущем')
    if not 0 <= (body.received_on-until).days <= WINDOW: raise HTTPException(422, f'Деньги за период приходят после его конца и не позже чем через {WINDOW} дней')
    e = db.scalar(select(Expected).where(Expected.tenant_id == user['tenant_id'], Expected.source_transaction_id == k, Expected.channel == channel, Expected.account == ACCOUNT))
    if not e:
        e, _ = service.create(db, user, 'expected', {'amount': period['amount'], 'currency': 'RUB', 'reference': k, 'source_ref': f'Отчёт {channel} за {since} — {period["until"]}',
            'source_transaction_id': k, 'source_note': 'Сумма к выплате по отчёту площадки' + (f' без: {", ".join(period["without"])}' if period['without'] else ''),
            'idempotency_key': str(uuid5(NAMESPACE_URL, f'{user["tenant_id"]}/payout/{k}')), 'channel': channel, 'account': ACCOUNT,
            'expected_on': (until+timedelta(days=1)).isoformat(), 'import_association': None})
    if service.state(e) in ('matched', 'shortfall_within_tolerance'): raise HTTPException(422, 'Период уже сверен')
    note = body.note.strip() or ('Разница принята' if body.decision == 'accept' else 'Расхождение, нужно разобраться')
    r, _ = service.create(db, user, 'receipt', {'amount': f'{body.amount:.2f}', 'currency': 'RUB', 'reference': k, 'source_ref': body.document.strip(),
        'source_transaction_id': body.document.strip(), 'source_note': note if len(note) >= 3 else note+'...', 'idempotency_key': body.idempotency_key,
        'channel': channel, 'account': ACCOUNT, 'bank_account_label': body.bank_account.strip(), 'received_on': body.received_on.isoformat()})
    pair = {'expected_id': e.id, 'expected_version': e.reconciliation_version, 'receipt_id': r.id, 'receipt_version': r.reconciliation_version, 'date_window_days': WINDOW}
    left = e.amount_minor-e.allocated_minor
    take = min(left, r.amount_minor-r.allocated_minor)
    short = left-take
    accept = body.decision == 'accept' and short > 0
    preview = service.preview(db, user, {**pair, 'tolerance': service.money(short if accept else 0)})
    if body.decision == 'mismatch' or not preview['can_allocate']:
        action, take, accept = 'exception', 0, False
    else:
        action = 'allocate'
    event, _ = service.record(db, user, {**pair, 'tolerance': service.money(short if accept else 0), 'preview_hash': preview['preview_hash'], 'action': action,
        'allocation': service.money(take), 'accept_shortfall': accept, 'source_note': note if len(note) >= 3 else note+'...', 'idempotency_key': str(uuid5(NAMESPACE_URL, body.idempotency_key+'/record'))})
    return {'state': service.state(e), 'action': action, 'allocated': service.money(take), 'task_created': bool(event.snapshot.get('task_created')), 'external_writes': 0}
