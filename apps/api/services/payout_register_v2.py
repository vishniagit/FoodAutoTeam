"""Payouts against bank receipts, period by period. The expected amount of each
closed settlement period comes from the marketplace reports (see payouts_v2);
a person enters what arrived in the bank and decides about any difference.
Records go through the payout reconciliation service with its unchangeable
history; nothing is read from or sent to the bank."""
from . import calc_settings
from ..security import effective_roles
from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5, UUID
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from ..models import Task
from ..opex_models import OpexEntry
from . import cash_ledger
from .bank_statements import AUTOMATIC
from .platform_finance_cache import finance_cached
from ..payout_reconciliation_models import ExpectedPayout as Expected, BankReceipt as Receipt, PayoutReconciliationEvent
from ..security import permissions
from . import payout_reconciliation as service
from . import payouts_v2
from .marketplace_reports import today as moscow_today
from .tasks_v2 import ACTIVE

CHANNELS = {'wb': 'WB', 'ozon': 'Ozon'}
ACCOUNT = 'основной кабинет'
STATE = {'waiting': 'Ждём деньги', 'matched': 'Сошлось', 'accepted': 'Разница принята', 'mismatch': 'Расхождение', 'partial': 'Пришло частично'}


class Received(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    received_on: date
    bank_account: str = Field(min_length=1, max_length=100)
    document: str = Field(min_length=1, max_length=100)
    note: str = Field(default='', max_length=2000)
    approval_reason: str = Field(default='', max_length=1000)
    decision: str = Field(default='mismatch', pattern='^(accept|mismatch)$')
    idempotency_key: str = Field(min_length=36, max_length=36)

    @field_validator('amount',mode='before')
    @classmethod
    def exact_amount(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Передайте сумму точной десятичной строкой')
        return value


def key(provider, since):
    return f'{provider}:{since}'


def period_references(db, tenant, periods):
    """Keep the original period key for the primary cabinet."""
    primary = {}
    accounts = payouts_v2.settlement_accounts(db, tenant)
    for account in sorted(accounts, key=lambda a: (a.account_key not in ('main', 'default', 'one'), a.account_key, a.id)):
        primary.setdefault(account.provider, account.id)
    for period in periods:
        reference = period['since']
        account_id = period.get('account_id')
        if account_id and account_id != primary.get(period['provider'], account_id):
            reference += '@' + account_id
        yield reference, period


def open_amount(item):
    if item['state'] not in ('waiting', 'partial'):
        return Decimal(0)
    return max(Decimal(0), Decimal(item['amount']) - Decimal(item['received']))


def listing(db, user):
    return finance_cached(db,user,'f2-payout-register',lambda: _listing(db,user))


def _listing(db, user):
    window = calc_settings.get(db, user['tenant_id'], 'channels.payout_days')
    if 'finance.read' not in permissions(user): raise HTTPException(403, 'Нет доступа к финансам')
    tenant = user['tenant_id']
    periods = [p for p in payouts_v2.overview(db, user)['items'] if p['closed']]
    expected = {e.source_transaction_id: e for e in db.scalars(select(Expected).where(Expected.tenant_id == tenant, Expected.account == ACCOUNT))}
    receipts = {}
    for r in db.scalars(select(Receipt).where(Receipt.tenant_id == tenant, Receipt.account == ACCOUNT).order_by(Receipt.received_on)):
        if not r.reference.startswith('bank-statement:'):
            receipts.setdefault(r.reference, []).append((r, r.amount_minor))
    for allocation, receipt, reference in db.execute(select(
            PayoutReconciliationEvent.allocation_minor, Receipt, Expected.reference
        ).join(Receipt, PayoutReconciliationEvent.receipt_id == Receipt.id)
        .join(Expected, PayoutReconciliationEvent.expected_id == Expected.id)
        .where(PayoutReconciliationEvent.tenant_id == tenant, PayoutReconciliationEvent.action == 'allocate',
               Receipt.tenant_id == tenant, Expected.tenant_id == tenant, Receipt.reference.like('bank-statement:%'))):
        receipts.setdefault(reference, []).append((receipt, allocation))
    tasks = {t.object_ref for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.status.in_(ACTIVE), Task.source.like('payout%')))}
    bank_rows=list(db.scalars(cash_ledger.visible_query(db,user).where(OpexEntry.kind=='marketplace_income', OpexEntry.direction=='in',
        OpexEntry.planned.is_(False),OpexEntry.review.is_(False))))
    from ..domains.cash_ledger import payout_channel
    items = []
    for reference, p in period_references(db, tenant, periods):
        k = key(p['provider'], reference)
        e, got = expected.get(k), receipts.get(k, [])
        received = sum((Decimal(service.money(allocation)) for _, allocation in got), Decimal(0))
        amount = Decimal(p['amount'])
        state = 'waiting'
        if e:
            s = service.state(e)
            state = {'matched': 'matched', 'shortfall_within_tolerance': 'accepted', 'mismatch': 'mismatch'}.get(s, 'partial' if got else 'waiting')
        suggestions=[{'id':r.id,'version':r.version,'amount':service.money(int(r.amount*100)), 'received_on':str(r.day),'account':r.account,
            'counterparty':r.counterparty,'note':r.note,'difference':service.money(int((received+r.amount-(Decimal(service.money(e.amount_minor)) if e else amount))*100))}
            for r in bank_rows if not r.links.get('receipt_id') and payout_channel(r)==CHANNELS[p['provider']]
            and 0 <= (r.day-date.fromisoformat(p['until'])).days <= window
            and (not r.links.get('marketplace_account_id') or r.links['marketplace_account_id']==p['account_id'])]
        suggestions.sort(key=lambda item:(Decimal(item['difference'])!=0,abs(Decimal(item['difference'])),item['received_on'],item['id']))
        items.append({'suggestions':suggestions,'key': k, 'provider': p['provider'], 'channel': CHANNELS[p['provider']], 'since': p['since'], 'until': p['until'],
                      'account_id': p.get('account_id'), 'account_label': p.get('account_label'), 'reconcile_ref': reference,
                      'amount': str(amount if not e else Decimal(service.money(e.amount_minor))), 'report_amount': p['amount'], 'complete': p['complete'],
                      'without': p['without'], 'received': str(received), 'difference': str(received-(Decimal(service.money(e.amount_minor)) if e else amount)) if got else None,
                      'state': state, 'state_name': STATE[state], 'task': bool(e and any(t.startswith('payout') for t in tasks)),
                      'receipts': [{'on': r.received_on.isoformat(), 'amount': service.money(allocation),
                                    'bank_account': r.bank_account_label,
                                    'document': r.source_note if r.source_note == AUTOMATIC or r.reference.startswith('bank-statement:')
                                    else 'Запись журнала' if r.source_ref.startswith('cash-ledger:') else r.source_ref}
                                   for r, allocation in got]})
    return {'items': items, 'summary': {'waiting': sum(i['state'] == 'waiting' for i in items), 'mismatch': sum(i['state'] == 'mismatch' for i in items),
            'expected_open': str(sum((open_amount(item) for item in items), Decimal(0)))},
            'banks': sorted({r.bank_account_label for rs in receipts.values() for r, _ in rs}), 'today': moscow_today().isoformat(),
            'acceptance_threshold': '1000.00', 'can': {'write': 'finance.write' in permissions(user)}}


def expected_fact(db, user, reference, period):
    channel = CHANNELS[period['provider']]
    k = key(period['provider'], reference)
    tenant = user['tenant_id']
    existing = db.scalar(select(Expected).where(Expected.tenant_id == tenant, Expected.source_transaction_id == k,
                                                 Expected.channel == channel, Expected.account == ACCOUNT))
    if existing is not None:
        return existing
    expected, _ = service.create(db, user, 'expected', {'amount': period['amount'], 'currency': 'RUB', 'reference': k,
        'source_ref': f'Отчёт {channel} за {period["since"]} — {period["until"]}', 'source_transaction_id': k,
        'source_note': 'Сумма к выплате по отчёту площадки' + (f' без: {", ".join(period["without"])}' if period['without'] else ''),
        'idempotency_key': str(uuid5(NAMESPACE_URL, f'{tenant}/payout/{k}')), 'channel': channel, 'account': ACCOUNT,
        'expected_on': str(date.fromisoformat(period['until']) + timedelta(days=1)), 'import_association': None})
    return expected


def receive(db, user, provider, since, body, *, automatic=False):
    window = calc_settings.get(db, user['tenant_id'], 'channels.payout_days')
    """Registers the expected payout (once per period) and the receipt, then
    allocates it; a difference is accepted or recorded as a mismatch with a task."""
    if 'finance.write' not in permissions(user): raise HTTPException(403, 'Сверку записывает финансист')
    cash_ledger.ledger_lock(db,user['tenant_id'])
    if provider not in CHANNELS: raise HTTPException(404, 'Площадка не найдена')
    closed = [p for p in payouts_v2.overview(db, user)['items'] if p['closed']]
    period = next((p for reference, p in period_references(db, user['tenant_id'], closed) if p['provider'] == provider and reference == since), None)
    if not period: raise HTTPException(404, 'Закрытый период выплаты не найден')
    k, channel, until = key(provider, since), CHANNELS[provider], date.fromisoformat(period['until'])
    note = AUTOMATIC if automatic else 'Решение: '+body.decision+'; '+((body.approval_reason.strip()+'; '+body.note.strip()).strip('; ') or 'Сверка банковского поступления')
    if len(note)>2000:raise HTTPException(422,'Причина и комментарий вместе должны быть короче 1 960 символов')
    if body.received_on > moscow_today(): raise HTTPException(422, 'Дата поступления в будущем')
    if not 0 <= (body.received_on-until).days <= window: raise HTTPException(422, f'Деньги за период приходят после его конца и не позже чем через {window} дней')
    e = expected_fact(db, user, since, period)
    previous=db.scalar(select(Receipt).where(Receipt.tenant_id==user['tenant_id'],Receipt.idempotency_key==body.idempotency_key))
    if previous:
        if (previous.reference, previous.amount_minor, previous.received_on, previous.bank_account_label, previous.source_ref, previous.source_note) != (k,int(body.amount*100),body.received_on,body.bank_account.strip(),body.document.strip(),note):
            raise HTTPException(409,'Ключ поступления использован с другими параметрами')
        return {'state':service.state(e),'action':previous.last_action,'allocated':service.money(previous.allocated_minor),'task_created':previous.last_action=='exception','external_writes':0,'unchanged':True}
    if service.state(e) in ('matched', 'shortfall_within_tolerance'): raise HTTPException(422, 'Период уже сверен')
    from .pnl_period_lock import assert_month_open
    assert_month_open(db,user['tenant_id'],body.received_on)
    difference=abs(Decimal(service.money(e.amount_minor-e.allocated_minor))-body.amount)
    if automatic and difference:
        raise HTTPException(409, 'Сумма выплаты изменилась. Проверьте сопоставление')
    threshold=min(Decimal('1000.00'),Decimal(service.money(e.amount_minor))*Decimal('.01'))
    if body.decision=='accept' and difference > threshold:
        if 'head' not in effective_roles(user) or len(body.approval_reason.strip())<3:
            raise HTTPException(409,'Расхождение выше порога: нужно подтверждение руководителя с причиной')
    r, _ = service.create(db, user, 'receipt', {'amount': f'{body.amount:.2f}', 'currency': 'RUB', 'reference': k, 'source_ref': body.document.strip(),
        'source_transaction_id': body.document.strip(), 'source_note': note if len(note) >= 3 else note+'...', 'idempotency_key': body.idempotency_key,
        'channel': channel, 'account': ACCOUNT, 'bank_account_label': body.bank_account.strip(), 'received_on': body.received_on.isoformat()})
    pair = {'expected_id': e.id, 'expected_version': e.reconciliation_version, 'receipt_id': r.id, 'receipt_version': r.reconciliation_version, 'date_window_days': window}
    left = e.amount_minor-e.allocated_minor
    take = min(left, r.amount_minor-r.allocated_minor)
    short = left-take
    accept = body.decision == 'accept' and short > 0
    preview = service.preview(db, user, {**pair, 'tolerance': service.money(short if accept else 0)})
    if not preview['can_allocate']:
        action, take, accept = 'exception', 0, False
    else:
        action = 'allocate'
    event, _ = service.record(db, user, {**pair, 'tolerance': service.money(short if accept else 0), 'preview_hash': preview['preview_hash'], 'action': action,
        'allocation': service.money(take), 'accept_shortfall': accept, 'source_note': note if len(note) >= 3 else note+'...', 'idempotency_key': str(uuid5(NAMESPACE_URL, body.idempotency_key+'/record'))})
    if action=='allocate' and body.decision=='mismatch' and (short or r.amount_minor>take):
        pair.update(expected_version=e.reconciliation_version,receipt_version=r.reconciliation_version,tolerance='0.00')
        preview=service.preview(db,user,pair)
        event,_=service.record(db,user,{**pair,'preview_hash':preview['preview_hash'],'action':'exception','allocation':'0.00',
            'accept_shortfall':False,'source_note':note,'idempotency_key':str(uuid5(NAMESPACE_URL,body.idempotency_key+'/exception'))})
    from .audit import log
    log(db,user,'payout.received',{'provider':provider,'since':since,'receipt_id':r.id,'event_id':event.id,
                                 'state':service.state(e),'amount':f'{body.amount:.2f}'})
    return {'state': service.state(e), 'action': action, 'allocated': service.money(take), 'task_created': bool(event.snapshot.get('task_created')), 'external_writes': 0}


class Match(BaseModel):
    operation_id: str = Field(min_length=1,max_length=100)
    operation_version: int = Field(ge=1,strict=True)
    request_key: str = Field(min_length=36,max_length=36)
    expected_version: int | None = Field(default=None, ge=1, strict=True)
    periods: list[str] | None = Field(default=None, min_length=2, max_length=27)

    @field_validator('request_key')
    @classmethod
    def uuid_key(cls,value):
        return str(UUID(value))


def match(db,user,provider,since,body,*,automatic=False):
    if 'finance.write' not in permissions(user):raise HTTPException(403,'Нет права сверки выплат')
    cash_ledger.ledger_lock(db,user['tenant_id'])
    if body.periods:
        if provider != 'wb':
            raise HTTPException(422, 'Групповая сверка доступна для выплат WB')
        from .bank_payouts import confirm_group
        return confirm_group(db, user, cash_ledger.owned(db, user, body.operation_id), since, body)
    if provider == 'ym':
        from . import yandex_payments
        from .pnl_period_lock import assert_entry_open
        from types import SimpleNamespace
        entry = cash_ledger.owned(db, user, body.operation_id)
        if not entry.links.get('payout_id'):
            assert_entry_open(db, user['tenant_id'], entry)
        return yandex_payments.confirm(db, user, SimpleNamespace(
            expected_id=since, expected_version=body.expected_version, operation_id=body.operation_id,
            operation_version=body.operation_version, request_key=body.request_key), automatic=automatic)
    entry=cash_ledger.owned(db,user,body.operation_id)
    k=key(provider,since)
    if entry.links.get('payout_period')==k and entry.links.get('payout_request')==body.request_key:
        return {'id':entry.id,'unchanged':True}
    if entry.links.get('receipt_id') or entry.links.get('payout_id'):raise HTTPException(409,'Поступление уже сопоставлено')
    if entry.version!=body.operation_version:raise HTTPException(409,'Поступление изменилось; обновите предложения')
    from ..domains.cash_ledger import payout_channel
    if provider not in CHANNELS or payout_channel(entry)!=CHANNELS[provider] or entry.kind!='marketplace_income' or entry.direction!='in' or entry.planned or entry.review:
        raise HTTPException(422,'Выберите фактическое поступление нужной площадки')
    if entry.links.get('marketplace_account_id'):
        closed = [p for p in payouts_v2.overview(db, user)['items'] if p['closed']]
        if not any(reference == since and p['provider'] == provider and p['account_id'] == entry.links['marketplace_account_id']
                   for reference, p in period_references(db, user['tenant_id'], closed)):
            raise HTTPException(422, 'Поступление относится к другому кабинету')
    from .pnl_period_lock import assert_entry_open
    assert_entry_open(db,user['tenant_id'],entry)
    result=receive(db,user,provider,since,Received(amount=entry.amount,received_on=entry.day,bank_account=entry.account,
        document='cash-ledger:'+entry.id,decision='mismatch',idempotency_key=body.request_key), automatic=automatic)
    receipt=db.scalar(select(Receipt).where(Receipt.tenant_id==user['tenant_id'],Receipt.idempotency_key==body.request_key))
    from .cash_audit import save_revision
    from .operations import claim
    from .audit import log
    save_revision(db,user,entry);claim(db,entry,body.operation_version)
    entry.links={**entry.links,'receipt_id':receipt.id,'payout_period':k,'payout_request':body.request_key}
    save_revision(db,user,entry)
    log(db,user,'cash.payout_matched',{'id':entry.id,'period':k,'receipt_id':receipt.id, **({'method': AUTOMATIC} if automatic else {})})
    return {**result,'id':entry.id,'unchanged':False}
