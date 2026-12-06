"""Private bank imports and their projection into the existing cash ledger."""
from collections import Counter
from datetime import date
from decimal import Decimal
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ..opex_models import CashAccount, CashImport, OpexEntry
from ..pnl_models import PnlMonth
from . import bank_statement_reader as reader, cash_ledger
from .audit import log
from .cash_audit import save_revision
from .cash_import import CATEGORIES, digest, normalize
from .marketplace_reports import today
from .operations import claim

HREF = '/finance?tab=expenses&expenseTab=imports#bank-statements'
AUTOMATIC = 'Автоматически по выписке'
PROVIDERS = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
INNS = {'7721546864': 'wb', '9714053621': 'wb', '7704217370': 'ozon',
        '7736207543': 'ym', '9704254424': 'ym'}
NAMES = {
    'wb': ('вайлдберриз', 'рвб', 'wildberries'),
    'ozon': ('интернет решения', 'инт решения', 'озон', 'ozon'),
    'ym': ('яндекс маркет', 'яндекс', 'yandex market', 'yandex'),
}


def provider(inn, name, purpose):
    from_name = ' '.join(re.findall(r'[\w]+', normalize(name)))
    text = normalize(purpose)
    if text.startswith(('возврат', 'заем', 'кредит', 'штраф', 'комиссия банка')):
        return None
    settlement = any(word in text for word in (
        'выплат', 'перечисл', 'реализац', 'выручк', 'агентск', 'маркетплейс'))
    if inn in INNS:
        return INNS[inn] if inn != '7736207543' or settlement else None
    if inn:
        # An explicit different legal entity must not be overridden by purpose.
        return None
    legal_name = re.sub(r'^(?:ооо|ао|пао) ', '', from_name)
    if legal_name == 'маркет' and 'яндекс' in text and settlement:
        return 'ym'
    return next((channel for channel, names in NAMES.items() if legal_name in names), None) if settlement else None


def account_query(tenant):
    return select(CashAccount).where(CashAccount.tenant_id == tenant, CashAccount.code != 'manual')


def account_view(account):
    return dict(code=account.code, name=reader.redact(account.name),
                bank_name=reader.redact(account.bank_name or ''),
                number=reader.mask(account.bank_number), bic=account.bank_bic or '',
                currency=account.currency, is_primary=account.is_primary, version=account.version,
                statement_through=account.statement_through)


def private_columns(columns):
    return [{**column, 'label': reader.redact(column['label']), 'samples': []} for column in columns]


def accounts(db, user):
    return [account_view(account) for account in db.scalars(
        account_query(user['tenant_id']).order_by(CashAccount.is_primary.desc(), CashAccount.name, CashAccount.code))]


def save_account(db, user, body, code=None):
    tenant = user['tenant_id']
    cash_ledger.ledger_lock(db, tenant)
    values = body.model_dump(exclude={'version', 'number'})
    values.update(name=reader.redact(body.name), bank_name=reader.redact(body.bank_name))
    if code is None:
        if not body.number:
            raise HTTPException(422, 'Укажите номер банковского счёта')
        row = CashAccount(tenant_id=tenant, code='bank-' + uuid4().hex,
                          opening_on=date(2000, 1, 1), opening_verified=False)
        db.add(row)
    else:
        row = db.scalar(account_query(tenant).where(CashAccount.code == code))
        if row is None:
            raise HTTPException(404, 'Счёт не найден')
        if row.bank_number and body.number and row.bank_number != body.number:
            raise HTTPException(422, 'Для другого номера создайте отдельный счёт')
        if row.currency != body.currency and db.scalar(select(OpexEntry.id).where(
                OpexEntry.tenant_id == tenant, OpexEntry.account == code).limit(1)):
            raise HTTPException(422, 'Валюту счёта с операциями изменить нельзя')
        claim(db, row, body.version)
    with db.no_autoflush:
        number = body.number or row.bank_number
        if not number:
            raise HTTPException(422, 'Укажите номер банковского счёта')
        if db.scalar(account_query(tenant).where(CashAccount.bank_number == number, CashAccount.code != row.code)):
            raise HTTPException(409, 'Такой банковский счёт уже зарегистрирован')
        if body.is_primary:
            for other in db.scalars(account_query(tenant).where(CashAccount.is_primary.is_(True), CashAccount.code != row.code)):
                claim(db, other, other.version)
                other.is_primary = False
                log(db, user, 'cash.bank_account_updated', {'code': other.code, 'version': other.version})
    row.bank_number = number
    for key, value in values.items():
        setattr(row, key, value)
    db.flush()
    log(db, user, 'cash.bank_account_created' if code is None else 'cash.bank_account_updated',
        {'code': row.code, 'version': row.version})
    return account_view(row)


def payroll(row):
    text = normalize(row['purpose'])
    return any(part in text for part in ('зарплат', 'заработн', 'оплате труда', 'зп за ', 'по реестру зп'))


def classified(db, tenant, row, account, account_map, document, key):
    direction = row['direction']
    channel = provider(row['inn'], row['counterparty'], row['purpose']) if direction == 'in' else None
    category_name = None
    if row['counter_account'] and row['counter_account'] in account_map:
        code, kind, channel = 'transfer', 'transfer', None
    elif payroll(row):
        code, kind, channel = 'salary', 'salary', None
    elif channel:
        code, kind = 'income', 'marketplace_income'
    else:
        rule = cash_ledger.resolve_rule(db, tenant, '', direction, counterparty=row['counterparty'],
                                        description=row['purpose'], account=account.code)
        from .cash_categories import allows_direction, spec
        category = spec(db, tenant, rule.category_code) if rule else None
        if category and category['active'] and category['kind'] == rule.kind and allows_direction(category, direction):
            code, kind = rule.category_code, rule.kind
            category_name = category['name']
        else:
            code, kind = '', 'unclassified'
    source = {'document': document, 'bank_source_key': key, 'bank_number': row['number'],
              'bank_counterparty_account': reader.mask(row['counter_account']), 'bank_provider': channel}
    label = category_name or CATEGORIES.get(code, ('Без статьи',))[0]
    return dict(paid_on=row['day'], period=row['day'][:7] + '-01', amount=row['amount'], account=account.code,
                direction=direction, kind=kind, category_code=code, category=label[:60],
                counterparty=row['counterparty'], note=row['purpose'], review=kind == 'unclassified',
                planned=False, source=source, source_key=key, issues=[])


def closed_months(db, tenant):
    return {row.strftime('%Y-%m') for row in db.scalars(select(PnlMonth.month).where(
        PnlMonth.tenant_id == tenant, PnlMonth.status == 'closed'))}


def assess(db, user, snapshot):
    tenant = user['tenant_id']
    account_map = {account.bank_number: account for account in db.scalars(account_query(tenant)) if account.bank_number}
    today_msk = today()
    closed = closed_months(db, tenant)
    private = cash_ledger.can_payroll(db, user)
    operations, display, candidate_by_line = [], [], []
    raw = snapshot['rows']
    for row, key in zip(raw, reader.source_keys(raw)):
        account = account_map.get(row['account'])
        data = dict(line=row['line'], day=row['day'], amount=row['amount'], direction=row['direction'],
                    account=account.name if account else reader.mask(row['account']), counterparty=row['counterparty'],
                    number=row['number'], counter_account=reader.mask(row['counter_account']),
                    status='unclear', provider=None, reason=None)
        display.append(data)
        if not account:
            data['reason'] = 'Добавьте счёт компании или свяжите его с существующим'
        elif account.currency != 'RUB':
            data['reason'] = 'Загрузка движений доступна для рублёвых счетов'
        elif row['day'] > today_msk.isoformat():
            data['reason'] = 'Дата операции ещё не наступила'
        else:
            operation = classified(db, tenant, row, account, account_map, snapshot['document'], key)
            operations.append(operation)
            candidate_by_line.append((row, operation, data))
    cash_ledger.match_statement(db, tenant, operations, bank=True)
    ids = {op['existing_id'] for op in operations if op.get('existing_id')}
    existing = {entry.id: entry for entry in db.scalars(select(OpexEntry).where(
        OpexEntry.tenant_id == tenant, OpexEntry.id.in_(ids)))} if ids else {}
    eligible = []
    for row, operation, data in candidate_by_line:
        previous = existing.get(operation.get('existing_id'))
        if not private and (operation['kind'] == 'salary' or previous and (
                previous.kind == 'salary' or previous.source.get('split_payroll'))):
            data.update(reason='Нужен личный доступ к зарплатным данным', amount=None, counterparty=None, counter_account=None)
            continue
        data['provider'] = operation['source']['bank_provider']
        if previous:
            data['status'] = 'existing'
            if not previous.deleted_at:
                eligible.append((operation, previous))
        elif operation['issues']:
            data['reason'] = ('Есть плановый платёж с такими реквизитами. Проверьте его в журнале'
                              if operation['issues'][0]['code'] == 'payment_confirmation_required'
                              else 'Найдено несколько операций с той же датой и суммой')
        elif row['day'][:7] in closed:
            data['reason'] = 'Месяц закрыт в P&L. Для проведения нужна корректировка месяца'
        else:
            data['status'] = 'new'
            eligible.append((operation, None))
    for raw_row, data in zip(raw, display):
        if not private and payroll(raw_row):
            data.update(amount=None, counterparty=None, counter_account=None)
        if data['account']:
            data['account'] = reader.redact(data['account'])
    display.extend(dict(line=issue['line'], status='unclear', reason=issue['reason']) for issue in snapshot['issues'])
    return sorted(display, key=lambda value: value['line']), eligible, account_map


def view(batch, rows):
    counts = Counter(row['status'] for row in rows)
    return dict(id=batch.id, version=batch.version, applied=batch.applied,
                new=counts['new'], existing=counts['existing'], unclear=counts['unclear'], rows=rows)


def preview(db, user, raw_file, operations, issues, sections=None, *, source_scope=None):
    tenant = user['tenant_id']
    document = digest(['bank_statement', raw_file])
    fingerprint = digest([document, user['id'], source_scope, operations, issues])
    cash_ledger.ledger_lock(db, tenant)
    batch = db.scalar(select(CashImport).where(CashImport.tenant_id == tenant, CashImport.fingerprint == fingerprint))
    if batch is None:
        batch = CashImport(tenant_id=tenant, fingerprint=fingerprint, name='Банковская выписка', created_by=user['id'],
                           snapshot={'bank_statement': {'rows': operations, 'issues': issues, 'sections': sections or {},
                                                       'document': document, 'private_file': raw_file}})
        db.add(batch)
        try:
            db.flush()
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(503, 'Не удалось сохранить выписку. Повторите загрузку') from None
        log(db, user, 'cash.bank_statement_previewed', {'id': batch.id, 'operations': len(operations), 'unclear': len(issues)})
    display, _, _ = assess(db, user, batch.snapshot['bank_statement'])
    return view(batch, display)


def preview_tabular(db, user, raw_file, rows, errors, sheet):
    operations, issues = reader.tabular(rows, {error['row'] for error in errors})
    issues.extend({'line': error['row'], 'reason': error['reason']} for error in errors)
    return preview(db, user, raw_file, operations, issues, source_scope=sheet)


def update_evidence(db, user, previous, operation):
    bank_key = operation['source_key']
    if previous.source.get('bank_source_key') == bank_key:
        return False
    save_revision(db, user, previous)
    claim(db, previous, previous.version)
    previous.source = {**previous.source, **{key: value for key, value in operation['source'].items() if key != 'document'}}
    if operation['kind'] in {'marketplace_income', 'transfer'} and previous.kind == 'unclassified':
        for field in ('kind', 'category_code', 'category', 'review'):
            setattr(previous, field, operation[field])
    save_revision(db, user, previous)
    log(db, user, 'cash.bank_statement_evidence_added', {'id': previous.id, 'version': previous.version})
    return True


def apply(db, user, identity, version):
    tenant = user['tenant_id']
    cash_ledger.ledger_lock(db, tenant)
    batch = db.scalar(select(CashImport).where(CashImport.tenant_id == tenant, CashImport.id == identity).with_for_update())
    if not batch or not batch.snapshot.get('bank_statement') or batch.created_by != user['id']:
        raise HTTPException(404, 'Выписка не найдена')
    if batch.applied:
        return dict(created=0, matched=0, existing=0, unclear=0, unchanged=True)
    if batch.version != version:
        raise HTTPException(409, 'Предпросмотр изменился. Загрузите файл ещё раз')
    snapshot = batch.snapshot['bank_statement']
    display, eligible, account_map = assess(db, user, snapshot)
    unclear = sum(row['status'] == 'unclear' for row in display)
    if not eligible:
        raise HTTPException(422, 'Нет операций, готовых к проведению. Проверьте строки выписки')
    cash_ledger.seed(db, tenant)
    created = existing = 0
    changed = False
    closed = closed_months(db, tenant)
    evidence = []
    latest = {}
    for operation, previous in eligible:
        day = date.fromisoformat(operation['paid_on'])
        account = operation['account']
        latest[account] = max(day, latest.get(account, day))
        if previous is not None:
            existing += 1
            if not any(day.strftime('%Y-%m') in closed for day in (previous.day, previous.period or previous.day)):
                changed |= update_evidence(db, user, previous, operation)
            evidence.append(previous)
            continue
        fields = {key: value for key, value in operation.items() if key not in {'paid_on', 'period', 'amount', 'issues'}}
        row = OpexEntry(tenant_id=tenant, created_by=user['id'], day=day,
                        period=day.replace(day=1), amount=Decimal(operation['amount']), **fields)
        db.add(row)
        save_revision(db, user, row)
        evidence.append(row)
        created += 1
        log(db, user, 'cash.bank_statement_entry_created', {'id': row.id})
    for number, account in account_map.items():
        if account.code not in latest:
            continue
        day = latest[account.code]
        opening = snapshot['sections'].get(number)
        if account.statement_through is None or day > account.statement_through:
            changed = True
            claim(db, account, account.version)
            account.statement_through = day
            if opening and not unclear and not account.opening_verified:
                opening_on = date.fromisoformat(opening[0])
                earlier = db.scalar(select(OpexEntry.id).where(
                    OpexEntry.tenant_id == tenant, OpexEntry.account == account.code, OpexEntry.day < opening_on,
                    OpexEntry.deleted_at.is_(None), OpexEntry.planned.is_(False)).limit(1))
                if not earlier and opening_on <= day:
                    account.opening_on, account.opening_balance, account.opening_verified = opening_on, Decimal(opening[1]), True
            log(db, user, 'cash.bank_account_statement_updated', {'code': account.code, 'version': account.version})
    from . import bank_payouts
    matched = bank_payouts.reconcile(db, user, evidence)
    if not unclear:
        claim(db, batch, batch.version)
        batch.applied = True
    if created or changed or matched or batch.applied:
        log(db, user, 'cash.bank_statement_applied', {'id': batch.id, 'created': created,
                                                     'existing': existing, 'unclear': unclear, 'matched': matched})
    return dict(created=created, existing=existing, unclear=unclear, matched=matched,
                unchanged=not (created or changed or matched))
